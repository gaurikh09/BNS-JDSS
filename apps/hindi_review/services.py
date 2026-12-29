"""
hindi_review.services
─────────────────────
Seeding, review actions, page rendering, quality hints, progress and export.
English Section fields are never written here.
"""
import csv
import io
import os
import re
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.audit.models import AuditAction, AuditEvent
from apps.legal_sources.models import EXPECTED_TOTAL_SECTIONS, HindiStatus, Section

from .models import (
    HindiIndexState, HindiReviewRevision, HindiSectionReview, ReasonGroup, ReviewStatus,
)

ACT_FILES = {"BNS": "bns_hi.pdf", "BNSS": "bnss_hi.pdf", "BSA": "bsa_hi.pdf"}
ACT_ORDER = {"BNSS": 0, "BNS": 1, "BSA": 2}        # BNSS has the most flagged sections
REASON_ORDER = {
    ReasonGroup.NEEDS_REVIEW: 0, ReasonGroup.MISSING: 1,
    ReasonGroup.UNMATCHED: 2, ReasonGroup.AUTO_VERIFIED: 3,
}
HUMAN_REASON = "human_verified"
DPI_CHOICES = (100, 150, 200)
DEFAULT_DPI = 150
_SRC_PAGES = re.compile(r"p\.(\d+)(?:-(\d+))?")


def natural_key(number: str) -> Tuple[int, str]:
    m = re.match(r"(\d+)(.*)", number or "")
    return (int(m.group(1)), m.group(2)) if m else (10 ** 6, number or "")


def pdf_path(act_code: str) -> Path:
    return Path(getattr(settings, "HINDI_PDF_DIR", "pdfs/hindi")) / ACT_FILES[act_code]


def pages_label(start: Optional[int], end: Optional[int]) -> str:
    if not start:
        return ""
    return f"{start}-{end or start}"


# ── Seed ──────────────────────────────────────────────────────────────

def load_ocr_text(act_code: str, sections: List[Section]) -> Dict[str, Dict]:
    """
    Per-section OCR text of the flagged sections. Only the page-level OCR lines
    are stored on disk (data/hindi_extract/<act>_<sha>_v3.json); they are split
    into sections again here, exactly as the importer did. Returns
    {section_number: {title, text, page_start, page_end}} (pages 1-based).
    """
    from ai.extraction.hindi_sections import split_sections
    from apps.legal_sources import hindi_import as hi

    data = hi.extract_pages(act_code, pdf_path(act_code), workers=1)
    expected = sorted({s.section_number for s in sections}, key=natural_key)
    split = split_sections(
        data["pages"], expected, {s.section_number: s.heading for s in sections},
        indent=data["indent"])
    return {
        num: {"title": p.title, "text": p.text,
              "page_start": p.page_start + 1, "page_end": p.page_end + 1}
        for num, p in split.sections.items()
    }


def seed_reviews(ocr_loader=load_ocr_text, log=lambda m: None) -> Dict[str, int]:
    """Create the missing review rows. Existing rows are never touched."""
    existing = set(HindiSectionReview.objects.values_list("section_id", flat=True))
    todo = [s for s in Section.objects.select_related("act").order_by("act__code", "id")
            if s.id not in existing]
    created = {"flagged": 0, "auto_verified": 0}
    ocr: Dict[str, Dict[str, Dict]] = {}
    rows = []
    for act_code in sorted({s.act.code for s in todo}):
        flagged = [s for s in todo if s.act.code == act_code and s.hindi_status != HindiStatus.VERIFIED]
        if flagged and ocr_loader is not None:
            try:
                ocr[act_code] = ocr_loader(act_code, [s for s in todo if s.act.code == act_code])
            except Exception as exc:    # no PDF / cache: rows are still created, text empty
                log(f"  {act_code}: OCR text unavailable ({exc})")
                ocr[act_code] = {}
    for s in todo:
        if s.hindi_status == HindiStatus.VERIFIED:
            group, title, text = ReasonGroup.AUTO_VERIFIED, s.title_hi, s.text_hi
            created["auto_verified"] += 1
            start = end = None
        else:
            group = s.hindi_status if s.hindi_status in ReasonGroup.values else ReasonGroup.NEEDS_REVIEW
            found = ocr.get(s.act.code, {}).get(s.section_number)
            title, text = (found["title"], found["text"]) if found else ("", "")
            start = end = None
            created["flagged"] += 1
        if found_pages := _SRC_PAGES.search(s.hindi_source or ""):
            start = int(found_pages.group(1))
            end = int(found_pages.group(2) or start)
        rows.append(HindiSectionReview(
            section=s, status=ReviewStatus.PENDING, reason_group=group,
            reason_code=s.hindi_reason or "",
            ocr_title=title, ocr_text=text, ocr_source=s.hindi_source or "",
            orig_hindi_status=s.hindi_status, orig_hindi_reason=s.hindi_reason or "",
            orig_section_title_hi=s.title_hi, orig_section_text_hi=s.text_hi,
            title_hi=title, text_hi=text, page_start=start, page_end=end,
        ))
    HindiSectionReview.objects.bulk_create(rows, batch_size=200)
    return created


# ── Queue ─────────────────────────────────────────────────────────────

def queue_sort_key(r: HindiSectionReview):
    return (
        0 if r.is_flagged else 1,
        ACT_ORDER.get(r.section.act.code, 9),
        REASON_ORDER.get(r.reason_group, 9),
        natural_key(r.section.section_number),
    )


def filtered_reviews(params) -> List[HindiSectionReview]:
    qs = HindiSectionReview.objects.select_related("section", "section__act")
    act = (params.get("act") or "").upper()
    if act:
        qs = qs.filter(section__act__code=act)
    if params.get("status") in ReviewStatus.values:
        qs = qs.filter(status=params["status"])
    if params.get("reason") in ReasonGroup.values:
        qs = qs.filter(reason_group=params["reason"])
    q = (params.get("q") or "").strip()
    if q:
        qs = qs.filter(section__section_number__icontains=q)
    return sorted(qs, key=queue_sort_key)


def next_pending(review: HindiSectionReview) -> Optional[HindiSectionReview]:
    """Next pending review after this one in the default queue order."""
    ordered = [r for r in filtered_reviews({"status": ReviewStatus.PENDING}) if r.pk != review.pk]
    me = queue_sort_key(review)
    after = [r for r in ordered if queue_sort_key(r) > me]
    return (after or ordered or [None])[0]


def progress() -> Dict:
    rows = HindiSectionReview.objects.values("section__act__code").annotate(
        total=Count("id"), approved=Count("id", filter=Q(status=ReviewStatus.APPROVED)),
        flagged=Count("id", filter=~Q(reason_group=ReasonGroup.AUTO_VERIFIED)),
        flagged_approved=Count("id", filter=Q(status=ReviewStatus.APPROVED) & ~Q(
            reason_group=ReasonGroup.AUTO_VERIFIED)))
    per_act = {r["section__act__code"]: r for r in rows}
    total = sum(r["total"] for r in per_act.values())
    approved = sum(r["approved"] for r in per_act.values())
    return {
        "total": total, "approved": approved,
        "percent": round(100 * approved / total, 1) if total else 0.0,
        "expected_total": EXPECTED_TOTAL_SECTIONS,
        "flagged": sum(r["flagged"] for r in per_act.values()),
        "flagged_approved": sum(r["flagged_approved"] for r in per_act.values()),
        "per_act": [
            {"act": a, **{k: per_act[a][k] for k in ("total", "approved", "flagged", "flagged_approved")}}
            for a in sorted(per_act, key=lambda a: ACT_ORDER.get(a, 9))],
    }


# ── Review actions ────────────────────────────────────────────────────

class ReviewError(ValueError):
    pass


def _audit(review: HindiSectionReview, user, diff: Dict, reason: str) -> None:
    AuditEvent.objects.create(
        table_name=HindiSectionReview._meta.db_table, object_id=str(review.pk),
        object_repr=str(review)[:500], action=AuditAction.UPDATE,
        actor=user, diff=diff, reason=reason)


def _set_section_hindi(section_id: int, **fields) -> None:
    # QuerySet.update(): English columns and updated_at stay untouched
    Section.objects.filter(pk=section_id).update(**fields)


def apply_action(review: HindiSectionReview, user, action: str, title: str, text: str,
                 note: str = "", page_start=None, page_end=None) -> HindiSectionReview:
    """
    action: save | approve | reject | second_look.
    Writes a revision row and an audit event; approve also updates Section.
    """
    if action not in ("save", "approve", "reject", "second_look"):
        raise ReviewError("Unknown action.")
    title = (title or "").strip()
    text = (text or "").replace("\r\n", "\n").strip()
    note = (note or "").strip()
    if action in ("reject", "second_look") and not note:
        raise ReviewError("A note is required to reject or mark 'needs second look'.")
    if action == "approve" and not text:
        raise ReviewError("The Hindi text is empty and cannot be approved.")
    if len(title) > 500:
        raise ReviewError("Title is longer than 500 characters.")
    for p in (page_start, page_end):
        if p is not None and p < 1:
            raise ReviewError("Page numbers start at 1.")
    if page_start and page_end and page_end < page_start:
        raise ReviewError("The last page is before the first page.")

    new_status = {
        "save": ReviewStatus.PENDING, "approve": ReviewStatus.APPROVED,
        "reject": ReviewStatus.REJECTED, "second_look": ReviewStatus.NEEDS_SECOND_LOOK,
    }[action]
    if page_start and not page_end:
        page_end = page_start

    with transaction.atomic():
        review = HindiSectionReview.objects.select_for_update().select_related(
            "section", "section__act").get(pk=review.pk)
        section = review.section
        before = {"status": review.status, "title_hi": review.title_hi, "text_hi": review.text_hi,
                  "pages": pages_label(review.page_start, review.page_end), "notes": review.notes}
        section_before = {"title_hi": section.title_hi, "text_hi": section.text_hi,
                          "hindi_status": section.hindi_status, "hindi_reason": section.hindi_reason}
        was_approved = review.status == ReviewStatus.APPROVED

        review.status = new_status
        review.title_hi, review.text_hi = title, text
        review.page_start, review.page_end = page_start, page_end
        if note:
            review.notes = note
        review.reviewer = user
        review.reviewed_at = timezone.now()
        review.save()

        section_after = None
        if action == "approve":
            section_after = {"title_hi": title, "text_hi": text,
                             "hindi_status": HindiStatus.VERIFIED, "hindi_reason": HUMAN_REASON}
        elif was_approved:      # any other action withdraws an earlier approval
            section_after = {"title_hi": review.orig_section_title_hi,
                             "text_hi": review.orig_section_text_hi,
                             "hindi_status": review.orig_hindi_status,
                             "hindi_reason": review.orig_hindi_reason}
        if section_after is not None:
            _set_section_hindi(section.pk, **section_after)
            state = HindiIndexState.get()
            state.dirty, state.changed_at = True, timezone.now()
            state.save()

        after = {"status": review.status, "title_hi": review.title_hi, "text_hi": review.text_hi,
                 "pages": pages_label(review.page_start, review.page_end), "notes": review.notes}
        HindiReviewRevision.objects.create(
            review=review, action=action, actor=user,
            status_before=before["status"], status_after=after["status"],
            title_before=before["title_hi"], title_after=after["title_hi"],
            text_before=before["text_hi"], text_after=after["text_hi"],
            pages_before=before["pages"], pages_after=after["pages"], note=note)
        diff = {k: {"old": before[k], "new": after[k]} for k in after if before[k] != after[k]}
        diff["action"] = action
        _audit(review, user, diff, note or action)
        if section_after is not None:
            AuditEvent.objects.create(
                table_name=Section._meta.db_table, object_id=str(section.pk),
                object_repr=str(section)[:500], action=AuditAction.UPDATE, actor=user,
                diff={k: {"old": section_before[k], "new": section_after[k]}
                      for k in section_after if section_before[k] != section_after[k]},
                reason=f"Hindi review {action}")
    return review


# ── Page images ───────────────────────────────────────────────────────

def page_count(act_code: str) -> int:
    import fitz
    with fitz.open(str(pdf_path(act_code))) as doc:
        return doc.page_count


def render_page(act_code: str, page_no: int, dpi: int = DEFAULT_DPI) -> Path:
    """PNG of one 1-based PDF page, cached under MEDIA_ROOT/hindi_review/pages."""
    import fitz
    if act_code not in ACT_FILES:
        raise ReviewError("Unknown act.")
    if dpi not in DPI_CHOICES:
        raise ReviewError("Unsupported dpi.")
    out = Path(settings.MEDIA_ROOT) / "hindi_review" / "pages" / f"{act_code.lower()}_{page_no:04d}_{dpi}.png"
    if out.exists():
        return out
    pdf = pdf_path(act_code)
    if not pdf.exists():
        raise FileNotFoundError(str(pdf))
    with fitz.open(str(pdf)) as doc:
        if not 1 <= page_no <= doc.page_count:
            raise ReviewError(f"Page {page_no} is outside 1-{doc.page_count}.")
        pix = doc[page_no - 1].get_pixmap(dpi=dpi)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(f".{os.getpid()}.tmp")
        pix.save(str(tmp), output="png")
    os.replace(tmp, out)
    return out


# ── Quality hints (advisory) ──────────────────────────────────────────

REASON_LABELS = {
    "empty": "Text is very short", "low_devanagari_share": "Low Devanagari share",
    "latin_garbage": "Latin letters in Hindi text", "legacy_font": "Legacy-font characters",
    "matra_order": "Vowel signs out of order", "length_ratio": "Length differs from English",
    "numbers_mismatch": "Numbers differ from English", "ocr_artifact": "Lost numbering such as ( )",
    "heading_too_long": "Title too long", "merged_sections": "Looks like several sections merged",
}


def quality_hints(title: str, text: str, english_text: str) -> Dict:
    from ai.extraction import hindi_quality as q
    norm = q.normalise_hindi(text)
    eng = english_text or ""
    share = q.devanagari_share(norm)
    ratio = len(norm) / max(1, len(eng)) if eng else None
    lo, hi = (q.LENGTH_RATIO_SHORT if len(eng) < q.SHORT_ENGLISH else q.LENGTH_RATIO)
    en_ints = q.integers(eng)
    jac = None
    missing = extra = []
    if len(en_ints) >= 1:
        hi_ints = q.integers(re.sub(r"^\s*\d{1,3}\s*\.\s*", "", norm))
        jac = len(en_ints & hi_ints) / len(en_ints | hi_ints)
        missing = sorted(en_ints - hi_ints, key=int)[:12]
        extra = sorted(hi_ints - en_ints, key=int)[:12]
    _, reasons = q.check_section(text, title, eng, "text")
    return {
        "devanagari_share": {"value": round(share, 3), "ok": share >= q.MIN_DEVANAGARI_SHARE,
                             "limit": f">= {q.MIN_DEVANAGARI_SHARE}"},
        "number_match": {"value": None if jac is None else round(jac, 2),
                         "ok": jac is None or len(en_ints) < 3 or jac >= q.MIN_NUMBER_JACCARD,
                         "limit": f">= {q.MIN_NUMBER_JACCARD} (English has 3+ numbers)",
                         "missing_in_hindi": missing, "extra_in_hindi": extra},
        "length_ratio": {"value": None if ratio is None else round(ratio, 2),
                         "ok": ratio is None or lo <= ratio <= hi, "limit": f"{lo} to {hi}"},
        "chars": len(norm),
        "flags": [{"code": r, "label": REASON_LABELS.get(r, r)} for r in reasons],
    }


# ── Export ────────────────────────────────────────────────────────────

EXPORT_COLUMNS = [
    "act", "section", "reason_group", "reason_code", "status", "reviewer", "reviewed_at",
    "pages", "edited", "notes", "revisions", "ocr_title", "ocr_text", "title_hi", "text_hi",
]


def export_csv() -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(EXPORT_COLUMNS)
    qs = HindiSectionReview.objects.select_related("section", "section__act", "reviewer")
    rows = sorted(qs, key=queue_sort_key)
    counts = dict(HindiReviewRevision.objects.values_list("review_id").annotate(
        n=Count("id")))
    for r in rows:
        w.writerow([
            r.section.act.code, r.section.section_number, r.reason_group, r.reason_code, r.status,
            r.reviewer.username if r.reviewer else "",
            r.reviewed_at.isoformat() if r.reviewed_at else "",
            pages_label(r.page_start, r.page_end), "yes" if r.edited else "no", r.notes,
            counts.get(r.pk, 0), r.ocr_title, r.ocr_text, r.title_hi, r.text_hi])
    return buf.getvalue()


# ── Hindi index ───────────────────────────────────────────────────────

def mark_index_rebuilt() -> None:
    state = HindiIndexState.get()
    state.dirty, state.last_rebuilt_at = False, timezone.now()
    state.save()
