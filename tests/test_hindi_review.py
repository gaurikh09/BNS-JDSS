"""Tests for the Hindi human-review screen (apps/hindi_review)."""
import csv
import io

import pytest
from django.test import Client
from django.urls import reverse

from apps.audit.models import AuditEvent
from apps.hindi_review import services
from apps.hindi_review.models import (
    HindiIndexState, HindiReviewRevision, HindiSectionReview, ReviewStatus,
)
from apps.legal_sources.models import Act, Section

HI_OK = "इस संहिता के अधीन कोई भी व्यक्ति तीन वर्ष के कारावास से दण्डनीय होगा और जुर्माने का भी दायी होगा।"
EN_TEXT = "Whoever commits this offence shall be punished with imprisonment up to 3 years and fine."


@pytest.fixture
def sections(db):
    acts = {c: Act.objects.create(code=c, full_name=c, year=2023) for c in ("BNS", "BNSS", "BSA")}
    rows = {}
    spec = [
        ("BNSS", "10", "needs_review", "numbers_mismatch", "", "bnss_hi.pdf p.2-3"),
        ("BNSS", "11", "missing", "no_number", "", ""),
        ("BNS", "5", "unmatched", "merged_sections", "", "bns_hi.pdf p.1-1"),
        ("BNS", "6", "verified", "", HI_OK, "bns_hi.pdf p.1-1"),
        ("BSA", "7", "verified", "", HI_OK, "bsa_hi.pdf p.1-1"),
    ]
    for code, num, st, reason, text, src in spec:
        rows[(code, num)] = Section.objects.create(
            act=acts[code], section_number=num, heading=f"Heading {num}", statutory_text=EN_TEXT,
            hindi_status=st, hindi_reason=reason, text_hi=text, title_hi="शीर्षक" if text else "",
            hindi_source=src)
    return rows


def fake_ocr(act_code, secs):
    return {s.section_number: {"title": "ओसीआर शीर्षक", "text": HI_OK + " 7", "page_start": 2, "page_end": 3}
            for s in secs if s.hindi_status != "verified" and s.hindi_status != "missing"}


@pytest.fixture
def seeded(sections):
    services.seed_reviews(ocr_loader=fake_ocr)
    return sections


def login(user):
    c = Client()
    c.force_login(user)
    return c


# ── seed ──────────────────────────────────────────────────────────────

def test_seed_creates_rows_pending_and_idempotent(sections):
    first = services.seed_reviews(ocr_loader=fake_ocr)
    assert first == {"flagged": 3, "auto_verified": 2}
    assert HindiSectionReview.objects.count() == 5
    assert not HindiSectionReview.objects.exclude(status=ReviewStatus.PENDING).exists()
    r = HindiSectionReview.objects.get(section=sections[("BNSS", "10")])
    assert r.ocr_text.startswith(HI_OK) and r.text_hi == r.ocr_text
    assert (r.page_start, r.page_end) == (2, 3)
    assert HindiSectionReview.objects.get(section=sections[("BNSS", "11")]).page_start is None
    auto = HindiSectionReview.objects.get(section=sections[("BNS", "6")])
    assert auto.reason_group == "auto_verified" and auto.ocr_text == HI_OK
    # a second run changes nothing, even after a reviewer edited a row
    r.text_hi = "edited"
    r.save()
    second = services.seed_reviews(ocr_loader=fake_ocr)
    assert second == {"flagged": 0, "auto_verified": 0}
    assert HindiSectionReview.objects.count() == 5
    r.refresh_from_db()
    assert r.text_hi == "edited"


def test_seed_without_ocr_cache_still_creates_rows(sections):
    def boom(*a):
        raise RuntimeError("no cache")
    services.seed_reviews(ocr_loader=boom)
    assert HindiSectionReview.objects.count() == 5
    assert HindiSectionReview.objects.get(section=sections[("BNSS", "10")]).ocr_text == ""


# ── permissions ───────────────────────────────────────────────────────

def test_queue_permissions(seeded, reviewer_user, admin_user, prosecution_user, defence_user, research_user):
    url = reverse("hindi_review:queue")
    anon = Client().get(url)
    assert anon.status_code == 302 and "/hindi-review/login/" in anon["Location"]
    for u in (prosecution_user, defence_user, research_user):
        assert login(u).get(url).status_code == 403
    for u in (reviewer_user, admin_user):
        assert login(u).get(url).status_code == 200


def test_other_endpoints_forbidden_for_other_roles(seeded, prosecution_user, reviewer_user):
    r = HindiSectionReview.objects.first()
    c = login(prosecution_user)
    assert c.get(reverse("hindi_review:review", args=[r.pk])).status_code == 403
    assert c.post(reverse("hindi_review:review", args=[r.pk]), {"action": "approve", "text_hi": "x"}).status_code == 403
    assert c.get(reverse("hindi_review:export")).status_code == 403
    assert c.get(reverse("hindi_review:page_image", args=[r.pk, 1])).status_code == 403
    assert c.post(reverse("hindi_review:hints", args=[r.pk])).status_code == 403
    # only admins rebuild the index
    assert login(reviewer_user).post(reverse("hindi_review:rebuild_index")).status_code == 403
    r.refresh_from_db()
    assert r.status == ReviewStatus.PENDING


# ── approve / reject ──────────────────────────────────────────────────

def test_approve_writes_hindi_fields_and_keeps_english(seeded, reviewer_user):
    sec = seeded[("BNSS", "10")]
    before_en = Section.objects.filter(pk=sec.pk).values(
        "heading", "statutory_text", "punishment", "plain_explanation", "updated_at").get()
    r = HindiSectionReview.objects.get(section=sec)
    resp = login(reviewer_user).post(reverse("hindi_review:review", args=[r.pk]), {
        "action": "approve", "title_hi": "सही शीर्षक", "text_hi": HI_OK, "page_start": "2", "page_end": "3"})
    assert resp.status_code == 302
    sec.refresh_from_db()
    assert (sec.title_hi, sec.text_hi) == ("सही शीर्षक", HI_OK)
    assert sec.hindi_status == "verified" and sec.hindi_reason == "human_verified"
    assert sec.hindi_display_ok
    after_en = Section.objects.filter(pk=sec.pk).values(
        "heading", "statutory_text", "punishment", "plain_explanation", "updated_at").get()
    assert after_en == before_en
    r.refresh_from_db()
    assert r.status == ReviewStatus.APPROVED and r.reviewer == reviewer_user and r.reviewed_at
    assert r.ocr_text.startswith(HI_OK)         # original kept
    assert HindiIndexState.get().dirty


def test_approve_empty_text_rejected(seeded, reviewer_user):
    r = HindiSectionReview.objects.get(section=seeded[("BNSS", "11")])
    with pytest.raises(services.ReviewError):
        services.apply_action(r, reviewer_user, "approve", "", "  ")
    r.refresh_from_db()
    assert r.status == ReviewStatus.PENDING


def test_reject_needs_note_and_does_not_touch_section(seeded, reviewer_user):
    sec = seeded[("BNSS", "10")]
    r = HindiSectionReview.objects.get(section=sec)
    with pytest.raises(services.ReviewError):
        services.apply_action(r, reviewer_user, "reject", "", r.text_hi)
    services.apply_action(r, reviewer_user, "reject", "", r.text_hi, note="scan is unreadable")
    r.refresh_from_db()
    sec.refresh_from_db()
    assert r.status == ReviewStatus.REJECTED and r.notes == "scan is unreadable"
    assert sec.text_hi == "" and sec.hindi_status == "needs_review"


def test_withdrawing_an_approval_restores_the_section(seeded, reviewer_user):
    sec = seeded[("BNSS", "10")]
    r = HindiSectionReview.objects.get(section=sec)
    services.apply_action(r, reviewer_user, "approve", "t", HI_OK)
    services.apply_action(r, reviewer_user, "second_look", "t", HI_OK, note="doubt a number")
    sec.refresh_from_db()
    assert sec.text_hi == "" and sec.hindi_status == "needs_review"
    assert sec.hindi_reason == "numbers_mismatch"
    r.refresh_from_db()
    assert r.status == ReviewStatus.NEEDS_SECOND_LOOK


# ── audit and revisions ───────────────────────────────────────────────

def test_audit_events_and_revision_history(seeded, reviewer_user):
    sec = seeded[("BNSS", "10")]
    r = HindiSectionReview.objects.get(section=sec)
    original = r.text_hi
    services.apply_action(r, reviewer_user, "save", "T1", HI_OK + " एक")
    services.apply_action(r, reviewer_user, "approve", "T2", HI_OK + " दो", note="checked")
    revs = list(HindiReviewRevision.objects.filter(review=r).order_by("id"))
    assert [v.action for v in revs] == ["save", "approve"]
    assert revs[0].text_before == original and revs[0].text_after == HI_OK + " एक"
    assert revs[1].text_before == HI_OK + " एक" and revs[1].text_after == HI_OK + " दो"
    assert revs[1].status_before == "pending" and revs[1].status_after == "approved"
    assert revs[1].actor == reviewer_user and revs[1].note == "checked"

    ev = AuditEvent.objects.filter(table_name="hindi_review_hindisectionreview", object_id=str(r.pk))
    assert ev.count() == 2
    last = ev.order_by("created_at", "id").last()
    assert last.actor == reviewer_user and last.action == "UPDATE"
    assert last.diff["text_hi"] == {"old": HI_OK + " एक", "new": HI_OK + " दो"}
    assert last.diff["status"] == {"old": "pending", "new": "approved"}
    sec_ev = AuditEvent.objects.get(
        table_name="legal_sources_section", object_id=str(sec.pk), action="UPDATE", reason="Hindi review approve")
    assert sec_ev.diff["hindi_status"]["new"] == "verified"
    assert sec_ev.diff["hindi_reason"]["new"] == "human_verified"
    assert "statutory_text" not in sec_ev.diff and "heading" not in sec_ev.diff


# ── review page and hints ─────────────────────────────────────────────

def test_review_page_renders_three_panes(seeded, reviewer_user):
    r = HindiSectionReview.objects.get(section=seeded[("BNSS", "10")])
    html = login(reviewer_user).get(reverse("hindi_review:review", args=[r.pk])).content.decode()
    assert 'lang="hi"' in html and "Devanagari" in html and EN_TEXT in html
    assert html.count(HI_OK) >= 1 and "pdf-img" in html


def test_hints_endpoint(seeded, reviewer_user):
    r = HindiSectionReview.objects.get(section=seeded[("BNSS", "10")])
    c = login(reviewer_user)
    ok = c.post(reverse("hindi_review:hints", args=[r.pk]), {"title_hi": "", "text_hi": HI_OK}).json()
    assert ok["devanagari_share"]["ok"] and ok["number_match"]["ok"]
    bad = c.post(reverse("hindi_review:hints", args=[r.pk]), {"title_hi": "", "text_hi": "abc 99"}).json()
    assert not bad["devanagari_share"]["ok"] and not bad["length_ratio"]["ok"]
    assert "3" in bad["number_match"]["missing_in_hindi"]


# ── page image endpoint ───────────────────────────────────────────────

@pytest.fixture
def pdf_dir(tmp_path, settings):
    import fitz
    doc = fitz.open()
    for i in range(3):
        doc.new_page().insert_text((72, 72), f"page {i + 1}")
    doc.save(str(tmp_path / "bnss_hi.pdf"))
    doc.close()
    settings.HINDI_PDF_DIR = str(tmp_path)
    settings.MEDIA_ROOT = str(tmp_path / "media")
    return tmp_path


def test_page_image_endpoint(seeded, reviewer_user, pdf_dir):
    r = HindiSectionReview.objects.get(section=seeded[("BNSS", "10")])
    c = login(reviewer_user)
    url = reverse("hindi_review:page_image", args=[r.pk, 2])
    resp = c.get(url)
    assert resp.status_code == 200 and resp["Content-Type"] == "image/png"
    body = b"".join(resp.streaming_content)
    assert body.startswith(b"\x89PNG")
    cached = pdf_dir / "media" / "hindi_review" / "pages" / "bnss_0002_150.png"
    assert cached.exists()
    assert c.get(reverse("hindi_review:page_image", args=[r.pk, 9])).status_code == 404
    assert c.get(reverse("hindi_review:page_image", args=[r.pk, 0])).status_code == 404
    assert c.get(url + "?dpi=9999").status_code == 404
    assert c.get(url + "?dpi=abc").status_code == 404


def test_page_image_missing_pdf_is_404(seeded, reviewer_user, tmp_path, settings):
    settings.HINDI_PDF_DIR = str(tmp_path)
    settings.MEDIA_ROOT = str(tmp_path / "m")
    r = HindiSectionReview.objects.get(section=seeded[("BNSS", "10")])
    assert login(reviewer_user).get(reverse("hindi_review:page_image", args=[r.pk, 1])).status_code == 404


# ── queue filters and progress ────────────────────────────────────────

def queue_ids(client, **params):
    resp = client.get(reverse("hindi_review:queue"), params)
    assert resp.status_code == 200
    return [(r.section.act.code, r.section.section_number) for r in resp.context["page"]]


def test_queue_default_order_flagged_first_bnss_first(seeded, reviewer_user):
    ids = queue_ids(login(reviewer_user))
    assert ids == [("BNSS", "10"), ("BNSS", "11"), ("BNS", "5"), ("BNS", "6"), ("BSA", "7")]


def test_queue_filters(seeded, reviewer_user):
    c = login(reviewer_user)
    assert queue_ids(c, act="BNS") == [("BNS", "5"), ("BNS", "6")]
    assert queue_ids(c, reason="missing") == [("BNSS", "11")]
    assert queue_ids(c, reason="auto_verified") == [("BNS", "6"), ("BSA", "7")]
    assert queue_ids(c, q="10") == [("BNSS", "10")]
    assert queue_ids(c, status="approved") == []
    services.apply_action(HindiSectionReview.objects.get(section=seeded[("BSA", "7")]),
                          reviewer_user, "approve", "t", HI_OK)
    assert queue_ids(c, status="approved") == [("BSA", "7")]
    assert queue_ids(c, status="pending", act="BSA") == []


def test_progress_counts(seeded, reviewer_user):
    c = login(reviewer_user)
    p = c.get(reverse("hindi_review:queue")).context["progress"]
    assert (p["approved"], p["total"]) == (0, 5)
    services.apply_action(HindiSectionReview.objects.get(section=seeded[("BNSS", "10")]),
                          reviewer_user, "approve", "t", HI_OK)
    services.apply_action(HindiSectionReview.objects.get(section=seeded[("BNS", "6")]),
                          reviewer_user, "approve", "t", HI_OK)
    html = c.get(reverse("hindi_review:queue")).content.decode()
    p = c.get(reverse("hindi_review:queue")).context["progress"]
    assert (p["approved"], p["total"], p["flagged_approved"], p["flagged"]) == (2, 5, 1, 3)
    per = {a["act"]: (a["approved"], a["total"]) for a in p["per_act"]}
    assert per == {"BNSS": (1, 2), "BNS": (1, 2), "BSA": (0, 1)}
    assert "Human verified 2 / 5" in html
    assert "Index needs rebuild" in html


# ── export ────────────────────────────────────────────────────────────

def test_export_csv(seeded, reviewer_user):
    services.apply_action(HindiSectionReview.objects.get(section=seeded[("BNSS", "10")]),
                          reviewer_user, "approve", "शीर्षक", HI_OK)
    resp = login(reviewer_user).get(reverse("hindi_review:export"))
    assert resp.status_code == 200 and "attachment" in resp["Content-Disposition"]
    rows = list(csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig"))))
    assert len(rows) == 5
    first = rows[0]
    assert (first["act"], first["section"], first["status"], first["reviewer"]) == (
        "BNSS", "10", "approved", reviewer_user.username)
    assert first["text_hi"] == HI_OK and first["revisions"] == "1"
