"""
datasets.services
──────────────────
NER annotation helpers: the document text that annotation offsets refer
to, and machine suggestions from ai/extraction/legal_ner.py saved as
unreviewed LegalNERAnnotation rows for a person to accept, relabel or
reject.
"""

import logging
from typing import Dict, List, Tuple

logger = logging.getLogger(__name__)

PAGE_SEPARATOR = "\n\n"


def document_text(document) -> Tuple[str, List[Dict]]:
    """
    The text annotation offsets refer to: every page's raw_text in page
    order, joined by a blank line. Returns (text, page_spans) where
    page_spans lists {"page", "start", "end"} for each page.
    """
    parts, spans, pos = [], [], 0
    for page in document.pages.order_by("page_number"):
        t = page.raw_text or ""
        if parts:
            parts.append(PAGE_SEPARATOR)
            pos += len(PAGE_SEPARATOR)
        parts.append(t)
        spans.append({"page": page.page_number, "start": pos, "end": pos + len(t)})
        pos += len(t)
    return "".join(parts), spans


def page_for_offset(spans: List[Dict], offset: int):
    for s in spans:
        if s["start"] <= offset < s["end"] or (offset == s["end"] and s is spans[-1]):
            return s["page"]
    return None


def suggest_entities(document) -> Dict[str, int]:
    """
    Run the legal NER tagger on a document and save each entity as an
    UNREVIEWED annotation. A span already annotated with the same offsets
    (suggested or added by hand, any status) is not suggested again, so
    re-running never undoes a review. Returns counts.
    """
    from ai.extraction.legal_ner import extract_entities
    from .models import LegalNERAnnotation, NERLabel

    text, spans = document_text(document)
    if not text.strip():
        return {"found": 0, "created": 0, "skipped_existing": 0, "skipped_label": 0}

    valid = {c[0] for c in NERLabel.choices}
    existing = set(
        LegalNERAnnotation.objects.filter(document_id=document.id)
        .values_list("start_char", "end_char")
    )
    entities = extract_entities(text)
    created = skipped_existing = skipped_label = 0
    rows = []
    for ent in entities:
        if ent.label not in valid:
            skipped_label += 1
            continue
        if (ent.start, ent.end) in existing:
            skipped_existing += 1
            continue
        existing.add((ent.start, ent.end))
        page = page_for_offset(spans, ent.start)
        rows.append(LegalNERAnnotation(
            document_id        = document.id,
            source_type        = document.document_type,
            start_char         = ent.start,
            end_char           = ent.end,
            text_span          = text[ent.start:ent.end],
            label              = ent.label,
            ai_suggested_label = ent.label,
            suggestion_source  = ent.source,
            annotation         = f"Suggested by legal NER ({ent.source}), page {page}.",
        ))
        created += 1
    LegalNERAnnotation.objects.bulk_create(rows)
    logger.info("NER suggestions for document %s: %d found, %d created",
                document.id, len(entities), created)
    return {"found": len(entities), "created": created,
            "skipped_existing": skipped_existing, "skipped_label": skipped_label}


def ner_agreement(queryset) -> Dict:
    """How often reviewers kept the machine label, over reviewed suggestions."""
    reviewed = queryset.exclude(ai_suggested_label="").filter(
        reviewer_status__in=["REVIEWED", "REJECTED"])
    n = reviewed.count()
    kept = sum(1 for a in reviewed.only("label", "ai_suggested_label", "reviewer_status")
               if a.reviewer_status == "REVIEWED" and a.label == a.ai_suggested_label)
    relabelled = reviewed.filter(reviewer_status="REVIEWED").count() - kept
    rejected = reviewed.filter(reviewer_status="REJECTED").count()
    return {"reviewed_suggestions": n, "kept": kept, "relabelled": relabelled,
            "rejected": rejected,
            "precision": round(kept / n, 3) if n else None}
