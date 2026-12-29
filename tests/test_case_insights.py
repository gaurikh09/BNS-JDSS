"""
Tests for the Similar Case Finder and the case Timeline / Contradiction graph.

A small deterministic bag-of-words encoder replaces bge-m3 so the tests need no
model download; the code under test is otherwise unchanged.
"""
import hashlib
import re
import uuid

import numpy as np
import pytest
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.test import Client
from rest_framework.test import APIClient

from apps.accounts.models import User, UserRole
from apps.cases import similar
from apps.cases.models import Case, CaseEmbedding, ProceduralEvent
from apps.cases.similar import ensure_embedding, rank_similar
from apps.datasets.models import ContradictionExample
from apps.documents.models import CaseDocument
from apps.evidence.models import EvidenceItem
from apps.legal_sources.models import Act, HindiStatus, Section
from apps.submissions.models import (
    Claim, ContradictionFlag, ContradictionStatus, LegalCitation, Submission,
)
from apps.witnesses.models import Witness, WitnessStatement

DIM = 96


class FakeEncoder:
    """Hashes words into a 96-d bag-of-words vector. Counts calls."""
    calls = 0

    def encode(self, texts, batch_size=32, show_progress=False):
        FakeEncoder.calls += len(texts)
        out = np.zeros((len(texts), DIM), dtype=np.float32)
        for i, t in enumerate(texts):
            for w in re.findall(r"[a-z]+", t.lower()):
                out[i, int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1.0
            n = np.linalg.norm(out[i])
            if n:
                out[i] /= n
        return out


@pytest.fixture(autouse=True)
def fake_encoder(monkeypatch, settings):
    FakeEncoder.calls = 0
    monkeypatch.setattr(similar, "_encoder", lambda: FakeEncoder())
    settings.SIMILAR_CASE_THRESHOLD = 0.5
    return FakeEncoder


def client_for(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


def make_case(number, owner, title, summary, **kw):
    return Case.objects.create(case_number=number, title=title, incident_summary=summary,
                               created_by=owner, is_synthetic=True, **kw)


THEFT = "mobile phone stolen from the market stall at night by an unknown man"


@pytest.fixture
def world(db, prosecution_user, defence_user, reviewer_user, admin_user):
    """A (prosecution + defence counsel), B and C (prosecution only, very similar
    to A), D (unrelated). C belongs to another prosecutor."""
    other = User.objects.create_user(username="pros2", password="Pw@123456", role=UserRole.PROSECUTION)
    a = make_case("T/A", prosecution_user, "Theft of a phone", THEFT)
    b = make_case("T/B", prosecution_user, "Phone theft at market", THEFT + " near the stall")
    c = make_case("T/C", other, "Another phone theft", THEFT + " in the night")
    d = make_case("T/D", prosecution_user, "Boundary wall dispute",
                  "neighbour constructed boundary wall over the shared land and refused to remove")
    a.counsel.add(defence_user)
    return dict(a=a, b=b, c=c, d=d, other=other)


# ── Permission filtering ─────────────────────────────────────────────

def test_defence_user_never_sees_foreign_cases(world, defence_user):
    resp = client_for(defence_user).get(f"/api/cases/{world['a'].id}/similar/")
    assert resp.status_code == 200
    assert resp.json()["results"] == []
    body = resp.content.decode()
    for foreign in ("T/B", "T/C", "T/D", "Phone theft at market", "Another phone theft"):
        assert foreign not in body


def test_defence_sees_similar_case_after_being_assigned(world, defence_user):
    world["b"].counsel.add(defence_user)
    ids = [r["case_number"] for r in client_for(defence_user).get(
        f"/api/cases/{world['a'].id}/similar/").json()["results"]]
    assert ids == ["T/B"]            # C and D are still invisible


def test_filing_in_a_case_makes_it_visible(world, defence_user):
    Submission.objects.create(case=world["c"], party="DEFENCE", submission_type="PETITION",
                              filed_by=defence_user)
    ids = [r["case_number"] for r in client_for(defence_user).get(
        f"/api/cases/{world['a'].id}/similar/").json()["results"]]
    assert ids == ["T/C"]


def test_foreign_case_is_404_not_403(world, defence_user):
    c = client_for(defence_user)
    foreign = c.get(f"/api/cases/{world['b'].id}/similar/")
    missing = c.get(f"/api/cases/{uuid.uuid4()}/similar/")
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
    assert client_for(defence_user).get(f"/api/cases/{world['b'].id}/timeline/").status_code == 404


def test_reviewer_sees_all_and_ranking_order(world, reviewer_user):
    res = client_for(reviewer_user).get(f"/api/cases/{world['a'].id}/similar/").json()["results"]
    assert {r["case_number"] for r in res} == {"T/B", "T/C"}       # D is below threshold
    assert res[0]["score"] >= res[1]["score"]
    assert all(r["case_number"] != "T/A" for r in res)              # never itself


def test_owner_does_not_see_other_prosecutors_case(world, prosecution_user):
    res = client_for(prosecution_user).get(f"/api/cases/{world['a'].id}/similar/").json()["results"]
    assert [r["case_number"] for r in res] == ["T/B"]


def test_rank_similar_uses_the_visibility_rule(world, defence_user):
    assert rank_similar(world["a"], defence_user, threshold=-1.0) == []


def test_anonymous_is_rejected(world, anon_client):
    assert anon_client.get(f"/api/cases/{world['a'].id}/similar/").status_code in (401, 403)
    assert anon_client.get(f"/api/cases/{world['a'].id}/timeline/").status_code in (401, 403)


def test_threshold_hides_unrelated_cases(world, reviewer_user, settings):
    settings.SIMILAR_CASE_THRESHOLD = 0.99
    data = client_for(reviewer_user).get(f"/api/cases/{world['d'].id}/similar/").json()
    assert data["results"] == [] and data["threshold"] == 0.99


# ── Embedding cache ──────────────────────────────────────────────────

def test_embedding_is_cached_and_reused(world):
    row, recomputed = ensure_embedding(world["a"])
    assert recomputed and row.dim == DIM and len(bytes(row.vector)) == DIM * 4
    calls = FakeEncoder.calls
    _, recomputed = ensure_embedding(world["a"])
    assert not recomputed and FakeEncoder.calls == calls


def test_new_claim_invalidates_embedding(world, prosecution_user):
    first, _ = ensure_embedding(world["a"])
    old_hash, old_vec = first.source_hash, bytes(first.vector)
    sub = Submission.objects.create(case=world["a"], party="PROSECUTION",
                                    submission_type="COMPLAINT", filed_by=prosecution_user)
    Claim.objects.create(submission=sub, claim_type="FACTUAL",
                         claim_text="accused fled on a red motorcycle towards the railway station")
    row, recomputed = ensure_embedding(world["a"])
    assert recomputed
    assert row.source_hash != old_hash and bytes(row.vector) != old_vec
    assert CaseEmbedding.objects.filter(case=world["a"]).count() == 1


def test_model_change_invalidates_embedding(world, settings):
    settings.EMBEDDING_MODEL = "model-one"
    ensure_embedding(world["a"])
    settings.EMBEDDING_MODEL = "model-two"
    row, recomputed = ensure_embedding(world["a"])
    assert recomputed and row.model_name == "model-two"


def test_management_command_builds_and_skips(world):
    call_command("build_case_embeddings")
    assert CaseEmbedding.objects.count() == 4
    calls = FakeEncoder.calls
    call_command("build_case_embeddings")
    assert FakeEncoder.calls == calls
    call_command("build_case_embeddings", force=True)
    assert FakeEncoder.calls == calls + 4


# ── Similar endpoint payload ─────────────────────────────────────────

def _section(act_code, number, heading, title_hi=""):
    act, _ = Act.objects.get_or_create(code=act_code, defaults={"full_name": act_code, "year": 2023})
    return Section.objects.create(
        act=act, section_number=number, heading=heading, statutory_text="text",
        title_hi=title_hi, text_hi="हिंदी पाठ" if title_hi else "",
        hindi_status=HindiStatus.VERIFIED if title_hi else HindiStatus.MISSING,
    )


def test_similar_payload_marks_shared_sections_and_hindi_titles(world, reviewer_user, prosecution_user):
    s303 = _section("BNS", "303", "Theft", "चोरी")
    s318 = _section("BNS", "318", "Cheating")
    for case, sec in ((world["a"], s303), (world["b"], s303), (world["b"], s318)):
        sub = Submission.objects.create(case=case, party="PROSECUTION", submission_type="COMPLAINT",
                                        filed_by=prosecution_user)
        LegalCitation.objects.create(submission=sub, act_code=sec.act.code,
                                     section_number=sec.section_number, verified_section=sec)
    data = client_for(reviewer_user).get(f"/api/cases/{world['a'].id}/similar/").json()
    assert set(data) >= {"case", "threshold", "embedding_model", "count", "results"}
    top = next(r for r in data["results"] if r["case_number"] == "T/B")
    assert {"case_id", "case_number", "title", "score", "sections", "shared_sections", "summary"} <= set(top)
    refs = {s["ref"]: s for s in top["sections"]}
    assert refs["BNS 303"]["shared"] is True and refs["BNS 303"]["title_hi"] == "चोरी"
    assert refs["BNS 318"]["shared"] is False
    assert top["sections"][0]["ref"] == "BNS 303"                 # shared sections first
    assert "BNS 303" in top["summary"] and "T/B" in top["summary"]


def test_top_k_parameter(world, reviewer_user):
    res = client_for(reviewer_user).get(f"/api/cases/{world['a'].id}/similar/?top_k=1").json()
    assert res["count"] == 1


# ── Timeline endpoint ────────────────────────────────────────────────

@pytest.fixture
def timeline_case(db, prosecution_user, defence_user):
    case = make_case("TL/1", prosecution_user, "State vs X", "summary", incident_date="2024-03-14")
    case.counsel.add(defence_user)
    ProceduralEvent.objects.create(case=case, event_date="2024-03-15", event_type="FIR Filed",
                                   description="FIR registered", recorded_by=prosecution_user)
    CaseDocument.objects.create(case=case, document_type="FIR", title="FIR copy", file="x.txt",
                                original_filename="fir.txt", uploader=prosecution_user)
    EvidenceItem.objects.create(case=case, category="DOCUMENTARY", description="CCTV clip",
                                evidence_ref="EV-1", party_relying="DEFENCE",
                                collection_date="2024-03-16", registered_by=prosecution_user)
    w = Witness.objects.create(case=case, name="W One", party_alignment="PROSECUTION")
    WitnessStatement.objects.create(witness=w, examination_type="EXAMINATION_IN_CHIEF",
                                    statement_text="I saw him", statement_date="2024-04-01")
    sp = Submission.objects.create(case=case, party="PROSECUTION", submission_type="COMPLAINT",
                                   filed_date="2024-03-20", filed_by=prosecution_user)
    sd = Submission.objects.create(case=case, party="DEFENCE", submission_type="COUNTER_AFFIDAVIT",
                                   filed_date="2024-05-02", filed_by=prosecution_user)
    ev = EvidenceItem.objects.get(case=case)
    c1 = Claim.objects.create(submission=sp, claim_type="FACTUAL", claim_text="He was at the shop at 9 pm",
                              evidence_refs=[str(ev.id)])
    c2 = Claim.objects.create(submission=sd, claim_type="FACTUAL", claim_text="He was at home at 9 pm")
    c3 = Claim.objects.create(submission=sd, claim_type="FACTUAL", claim_text="He owns no phone")
    c4 = Claim.objects.create(submission=sp, claim_type="FACTUAL", claim_text="The phone was seen in his hand")
    return dict(case=case, c1=c1, c2=c2, c3=c3, c4=c4, ev=ev)


def _flag(case, a, b, status=ContradictionStatus.OPEN, severity="MEDIUM"):
    return ContradictionFlag.objects.create(case=case, claim_a=a, claim_b=b, passage_a="pa", passage_b="pb",
                                            ai_explanation="they conflict", severity=severity, status=status)


def _example(case, a, b, label):
    return ContradictionExample.objects.create(case_id=case.id, text_a=a.claim_text, text_b=b.claim_text,
                                               relationship_label=label)


def test_timeline_structure(timeline_case, reviewer_user):
    d = client_for(reviewer_user).get(f"/api/cases/{timeline_case['case'].id}/timeline/").json()
    assert set(d) >= {"case", "case_number", "items", "links", "evidence_links", "stats"}
    kinds = {i["kind"] for i in d["items"]}
    assert kinds == {"registration", "incident", "event", "document", "evidence", "statement",
                     "submission", "claim"}
    for i in d["items"]:
        assert set(i) >= {"id", "kind", "party", "date", "date_source", "title", "detail"}
        assert i["party"] in ("prosecution", "defence", "neutral")
    dates = [i["date"] for i in d["items"]]
    assert dates == sorted(dates)
    by = {i["id"]: i for i in d["items"]}
    assert by[f"evidence-{timeline_case['ev'].id}"]["party"] == "defence"
    claim = by[f"claim-{timeline_case['c2'].id}"]
    assert claim["party"] == "defence" and claim["date"] == "2024-05-02"
    assert claim["date_source"] == "submission_filed_date"
    assert d["evidence_links"] == [{"claim": f"claim-{timeline_case['c1'].id}",
                                    "evidence": f"evidence-{timeline_case['ev'].id}"}]


def test_timeline_without_contradictions(timeline_case, reviewer_user):
    d = client_for(reviewer_user).get(f"/api/cases/{timeline_case['case'].id}/timeline/").json()
    assert d["links"] == [] and d["stats"]["contradictions"] == 0


def test_timeline_contradiction_links(timeline_case, reviewer_user):
    t = timeline_case
    _flag(t["case"], t["c2"], t["c1"])
    _example(t["case"], t["c2"], t["c1"], "DIRECT_CONTRADICTION")
    _flag(t["case"], t["c3"], t["c4"])
    _example(t["case"], t["c4"], t["c3"], "POSSIBLE_INCONSISTENCY")      # reversed order still matches
    _flag(t["case"], t["c1"], t["c3"], status=ContradictionStatus.DISMISSED)      # dismissed: no link
    _flag(t["case"], t["c1"], t["c4"])
    _example(t["case"], t["c1"], t["c4"], "DIFFERENT_CONTEXT")                    # not a contradiction
    d = client_for(reviewer_user).get(f"/api/cases/{t['case'].id}/timeline/").json()
    links = {(l["source"], l["target"]): l for l in d["links"]}
    assert len(d["links"]) == 2
    direct = links[(f"claim-{t['c2'].id}", f"claim-{t['c1'].id}")]
    assert direct["kind"] == "direct" and direct["label"] == "DIRECT_CONTRADICTION"
    assert direct["text_source"] == "He was at home at 9 pm" and direct["text_target"] == "He was at the shop at 9 pm"
    assert direct["party_source"] == "defence" and direct["party_target"] == "prosecution"
    possible = links[(f"claim-{t['c3'].id}", f"claim-{t['c4'].id}")]
    assert possible["kind"] == "possible"
    assert d["stats"]["contradictions"] == 1 and d["stats"]["possible_inconsistencies"] == 1


def test_timeline_flag_without_label_uses_severity(timeline_case, reviewer_user):
    t = timeline_case
    _flag(t["case"], t["c1"], t["c2"], severity="HIGH")
    d = client_for(reviewer_user).get(f"/api/cases/{t['case'].id}/timeline/").json()
    assert [l["kind"] for l in d["links"]] == ["direct"]


def test_timeline_permissions(timeline_case, prosecution_user, defence_user, world):
    url = f"/api/cases/{timeline_case['case'].id}/timeline/"
    assert client_for(prosecution_user).get(url).status_code == 200
    assert client_for(defence_user).get(url).status_code == 200          # assigned counsel
    stranger = User.objects.create_user(username="stranger", password="Pw@123456", role=UserRole.DEFENCE)
    assert client_for(stranger).get(url).status_code == 404


def test_timeline_claim_without_submission_date_uses_upload_date(db, prosecution_user, reviewer_user):
    case = make_case("TL/2", prosecution_user, "t", "s")
    sub = Submission.objects.create(case=case, party="DEFENCE", submission_type="PETITION")
    Claim.objects.create(submission=sub, claim_type="FACTUAL", claim_text="x")
    d = client_for(reviewer_user).get(f"/api/cases/{case.id}/timeline/").json()
    claim = next(i for i in d["items"] if i["kind"] == "claim")
    assert claim["date_source"] == "submission_created_at" and claim["date"]
    assert d["links"] == [] and d["evidence_links"] == []


def test_timeline_empty_case(db, prosecution_user):
    case = make_case("TL/3", prosecution_user, "t", "")
    d = client_for(prosecution_user).get(f"/api/cases/{case.id}/timeline/").json()
    assert [i["kind"] for i in d["items"]] == ["registration"]
    assert d["stats"]["claims"] == 0


def test_hindi_claim_text_is_returned_unchanged(db, prosecution_user):
    case = make_case("TL/4", prosecution_user, "t", "")
    sub = Submission.objects.create(case=case, party="PROSECUTION", submission_type="COMPLAINT",
                                    filed_date="2024-01-02")
    Claim.objects.create(submission=sub, claim_type="FACTUAL", claim_text="आरोपी ने मोबाइल चुराया",
                         language="hi", claim_text_en="Accused stole the phone")
    d = client_for(prosecution_user).get(f"/api/cases/{case.id}/timeline/").json()
    claim = next(i for i in d["items"] if i["kind"] == "claim")
    assert claim["detail"] == "आरोपी ने मोबाइल चुराया" and claim["language"] == "hi"


# ── Template rendering, EN and HI ────────────────────────────────────

def _page(url, lang):
    c = Client()
    c.cookies["django_language"] = lang
    return c.get(url, HTTP_ACCEPT_LANGUAGE=lang)


def test_case_detail_renders_similar_panel_in_english_and_hindi(world):
    url = f"/app/cases/{world['a'].id}/"
    en = _page(url, "en").content.decode()
    hi = _page(url, "hi").content.decode()
    assert 'id="similar-cases-card"' in en and "Similar cases" in en
    assert "समान मामले" in hi and "Similar cases</span>" not in hi
    assert 'lang="hi"' in hi and "Evidence timeline and contradiction graph" in en
    assert "साक्ष्य समय-रेखा और विरोधाभास ग्राफ़" in hi


def test_timeline_page_renders_in_english_and_hindi_with_local_libraries(world):
    url = f"/app/cases/{world['a'].id}/timeline/"
    en = _page(url, "en").content.decode()
    hi = _page(url, "hi").content.decode()
    assert "Contradiction graph" in en and "विरोधाभास ग्राफ़" in hi
    assert "Direct contradiction" in en and "प्रत्यक्ष विरोधाभास" in hi
    assert "Court / neutral" in en and "न्यायालय / तटस्थ" in hi
    for page in (en, hi):
        assert "/static/vendor/vis/vis-timeline-graph2d.min.js" in page
        assert "/static/vendor/vis/vis-network.min.js" in page
        assert not re.search(r'(src|href)="https?://', page)             # no CDN


def test_javascript_catalog_has_hindi_for_new_strings(world):
    import json
    esc = lambda s: json.dumps(s)[1:-1]            # the catalog is served ASCII-escaped
    hi = _page("/jsi18n/", "hi").content.decode()
    assert esc("पर्याप्त रूप से समान कोई मामला नहीं") in hi
    assert esc("%s प्रत्यक्ष विरोधाभास") in hi
    assert esc("पर्याप्त रूप से समान कोई मामला नहीं") not in _page("/jsi18n/", "en").content.decode()