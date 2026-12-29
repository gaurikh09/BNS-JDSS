"""
cases.timeline
--------------
Builds the data for the case Timeline and the Contradiction graph: one list of
dated items (registration, procedural events, document uploads, evidence,
witness statements, submissions, claims) and the links between claims.

Contradiction links come from ``ContradictionFlag`` (the AI-flagged claim
pairs). The label of a pair (DIRECT_CONTRADICTION or POSSIBLE_INCONSISTENCY)
is read from the matching ``ContradictionExample`` row, which is where the
labelling step and a reviewer's correction are stored. Flags a reviewer
DISMISSED, and pairs whose label is not a contradiction, are left out.
Claim text is returned exactly as stored (original language).
"""
from datetime import date, datetime
from typing import Dict, List, Optional

from django.utils import timezone

from .models import Case

PARTY_BY_VALUE = {"PROSECUTION": "prosecution", "DEFENCE": "defence"}
DIRECT = "DIRECT_CONTRADICTION"
POSSIBLE = "POSSIBLE_INCONSISTENCY"
TEXT_LIMIT = 600


def _party(value: Optional[str]) -> str:
    return PARTY_BY_VALUE.get(value or "", "neutral")


def _role_party(user) -> str:
    return _party(getattr(user, "role", None))


def _iso(value) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        if timezone.is_aware(value):
            value = timezone.localtime(value)
        return value.replace(microsecond=0).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _clip(text: str, n: int = TEXT_LIMIT) -> str:
    text = (text or "").strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def _item(item_id, kind, party, when, title, detail, date_source, **extra) -> Dict:
    d = {"id": item_id, "kind": kind, "party": party, "date": _iso(when),
         "date_source": date_source, "title": _clip(title, 200), "detail": _clip(detail)}
    d.update(extra)
    return d


def build_timeline(case: Case) -> Dict:
    from apps.documents.models import CaseDocument
    from apps.evidence.models import EvidenceItem
    from apps.submissions.models import Claim, ContradictionFlag, ContradictionStatus, Submission
    from apps.witnesses.models import WitnessStatement

    items: List[Dict] = []

    items.append(_item(f"case-{case.id}", "registration", "neutral", case.created_at,
                       case.case_number, case.title, "created_at"))
    if case.incident_date:
        items.append(_item(f"incident-{case.id}", "incident", "neutral", case.incident_date,
                           case.incident_location or case.case_number,
                           case.incident_summary, "incident_date"))

    for ev in case.events.all():
        items.append(_item(f"event-{ev.id}", "event", "neutral", ev.event_date, ev.event_type,
                           ev.description, "event_date", stage=ev.stage_after))

    for doc in CaseDocument.objects.filter(case=case).select_related("uploader"):
        items.append(_item(f"doc-{doc.id}", "document", _role_party(doc.uploader), doc.uploaded_at,
                           doc.title or doc.original_filename,
                           f"{doc.get_document_type_display()} · {doc.original_filename}",
                           "uploaded_at", doc_id=str(doc.id)))

    evidence = list(EvidenceItem.objects.filter(case=case))
    evidence_ids = set()
    for e in evidence:
        evidence_ids.add(str(e.id))
        when, src = (e.collection_date, "collection_date") if e.collection_date \
            else (e.created_at, "created_at")
        items.append(_item(f"evidence-{e.id}", "evidence", _party(e.party_relying), when,
                           e.evidence_ref or e.get_category_display(), e.description, src,
                           category=e.category))

    for st in (WitnessStatement.objects.filter(witness__case=case).select_related("witness")):
        when, src = (st.statement_date, "statement_date") if st.statement_date \
            else (st.created_at, "created_at")
        name = st.witness.alias or st.witness.name
        if st.witness.is_protected:
            name = st.witness.alias or "Protected witness"
        items.append(_item(f"statement-{st.id}", "statement", _party(st.witness.party_alignment),
                           when, name, st.summary or st.statement_text, src,
                           examination=st.examination_type))

    submissions = {s.id: s for s in Submission.objects.filter(case=case)}
    for s in submissions.values():
        when, src = (s.filed_date, "filed_date") if s.filed_date else (s.created_at, "created_at")
        items.append(_item(f"submission-{s.id}", "submission", _party(s.party), when,
                           s.title or s.get_submission_type_display(),
                           s.summary or s.ai_summary or s.get_submission_type_display(), src,
                           submission_type=s.submission_type))

    claims = list(Claim.objects.filter(submission__case=case).select_related("submission"))
    claim_ids = set()
    evidence_links = []
    for c in claims:
        sub = c.submission
        claim_ids.add(c.id)
        # Claims carry no event date of their own, so they sit at the date of
        # the submission that made them.
        when, src = (sub.filed_date, "submission_filed_date") if sub.filed_date \
            else (sub.created_at, "submission_created_at")
        items.append(_item(f"claim-{c.id}", "claim", _party(sub.party), when,
                           c.claim_text, c.claim_text, src,
                           claim_type=c.claim_type, language=c.language,
                           claim_text_en=c.claim_text_en, submission_id=str(sub.id)))
        for ref in c.evidence_refs or []:
            if str(ref) in evidence_ids:
                evidence_links.append({"claim": f"claim-{c.id}", "evidence": f"evidence-{ref}"})

    links = _contradiction_links(case, claim_ids, ContradictionFlag, ContradictionStatus)
    claim_party = {i["id"]: i["party"] for i in items if i["kind"] == "claim"}
    for l in links:
        l["party_source"] = claim_party.get(l["source"], "neutral")
        l["party_target"] = claim_party.get(l["target"], "neutral")

    # Dated items first in order, undated (should not happen) last.
    items.sort(key=lambda i: (i["date"] is None, i["date"] or "", i["id"]))
    return {
        "case": str(case.id),
        "case_number": case.case_number,
        "items": items,
        "links": links,
        "evidence_links": evidence_links,
        "stats": {
            "items": len(items),
            "claims": len(claim_ids),
            "contradictions": sum(1 for l in links if l["kind"] == "direct"),
            "possible_inconsistencies": sum(1 for l in links if l["kind"] == "possible"),
            "undated": sum(1 for i in items if i["date"] is None),
        },
    }


def _contradiction_links(case, claim_ids, ContradictionFlag, ContradictionStatus) -> List[Dict]:
    from apps.datasets.models import ContradictionExample

    flags = (ContradictionFlag.objects.filter(case=case)
             .exclude(status=ContradictionStatus.DISMISSED)
             .select_related("claim_a", "claim_b"))
    examples: Dict[frozenset, str] = {}
    for ex in ContradictionExample.objects.filter(case_id=case.id):
        examples[frozenset((ex.text_a, ex.text_b))] = ex.relationship_label

    links = []
    for f in flags:
        if f.claim_a_id not in claim_ids or f.claim_b_id not in claim_ids:
            continue
        label = examples.get(frozenset((f.claim_a.claim_text, f.claim_b.claim_text)))
        if label is None:
            # No labelling row: a HIGH flag counts as direct, the rest as possible.
            label = DIRECT if f.severity == "HIGH" else POSSIBLE
        if label not in (DIRECT, POSSIBLE):
            continue
        links.append({
            "id": f"flag-{f.id}",
            "source": f"claim-{f.claim_a_id}",
            "target": f"claim-{f.claim_b_id}",
            "label": label,
            "kind": "direct" if label == DIRECT else "possible",
            "severity": f.severity,
            "status": f.status,
            "text_source": f.claim_a.claim_text,
            "text_target": f.claim_b.claim_text,
            "explanation": f.ai_explanation,
        })
    return links
