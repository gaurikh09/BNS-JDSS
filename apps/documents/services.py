"""
documents.services
───────────────────
Business logic layer between Django views and the AI extraction layer.
Views call these functions; they never call ai/ modules directly.
"""

import hashlib
import logging
import os

from django.conf import settings

from .models import CaseDocument, DocumentPage, ExtractionStatus

logger = logging.getLogger(__name__)


def compute_sha256(file_obj) -> str:
    """Return hex SHA-256 digest of a file-like object. Resets position after reading."""
    h = hashlib.sha256()
    file_obj.seek(0)
    for chunk in iter(lambda: file_obj.read(65536), b""):
        h.update(chunk)
    file_obj.seek(0)
    return h.hexdigest()


def detect_mime_type(file_obj, filename: str) -> str:
    """
    Detect MIME type from file extension.
    python-magic is optional; fall back to extension mapping if unavailable.
    """
    try:
        import magic  # type: ignore
        file_obj.seek(0)
        header = file_obj.read(2048)
        file_obj.seek(0)
        return magic.from_buffer(header, mime=True)
    except Exception:
        pass

    ext = os.path.splitext(filename)[1].lower()
    mapping = {
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".doc": "application/msword",
        ".txt": "text/plain",
    }
    return mapping.get(ext, "application/octet-stream")


def extract_and_save(document: CaseDocument, force_ocr: bool = False) -> CaseDocument:
    """
    Run the extraction pipeline for a CaseDocument and persist results.

    Steps:
    1. Determine file type.
    2. Dispatch to the appropriate extractor (pdf / docx / txt).
    3. Save each page as a DocumentPage row.
    4. Update CaseDocument extraction_status and page_count.

    Returns the updated CaseDocument instance.
    """
    from ai.extraction.extractor import extract  # local import keeps AI layer separate

    document.extraction_status = ExtractionStatus.IN_PROGRESS
    document.save(update_fields=["extraction_status"])

    file_path = document.file.path
    mime = document.mime_type or detect_mime_type(open(file_path, "rb"), document.original_filename)

    try:
        result = extract(file_path=file_path, mime_type=mime, force_ocr=force_ocr)
    except Exception as exc:
        logger.exception("Extraction failed for document %s", document.id)
        document.extraction_status = ExtractionStatus.FAILED
        document.extraction_error = str(exc)
        document.save(update_fields=["extraction_status", "extraction_error"])
        return document

    # Delete any previous pages (re-extraction scenario)
    document.pages.all().delete()

    has_errors = False
    for page_result in result.pages:
        DocumentPage.objects.create(
            document=document,
            page_number=page_result.page_number,
            raw_text=page_result.text,
            has_text=bool(page_result.text.strip()),
            extraction_confidence=page_result.confidence,
            error_notes=page_result.error or "",
        )
        if page_result.error:
            has_errors = True

    needs_ocr = result.needs_ocr

    if needs_ocr:
        status = ExtractionStatus.NEEDS_OCR
    elif has_errors:
        status = ExtractionStatus.PARTIAL
    else:
        status = ExtractionStatus.COMPLETED

    document.extraction_status = status
    document.page_count = len(result.pages)
    document.extraction_error = "; ".join(result.errors) if result.errors else ""
    document.injection_check = check_document_injection(document, result.pages)
    document.save(update_fields=["extraction_status", "page_count", "extraction_error",
                                 "injection_check"])

    logger.info(
        "Extraction done: document=%s pages=%d status=%s",
        document.id,
        document.page_count,
        status,
    )
    return document


def check_document_injection(document, pages=None) -> dict:
    """Scan every page for prompt-injection text. Each hit carries its page
    number. Logged as a warning; the text itself is not changed."""
    from ai.extraction.injection_detector import injection_summary

    if pages is None:
        pages = [(p.page_number, p.raw_text) for p in document.pages.all()]
    else:
        pages = [(p.page_number, p.text) for p in pages]

    hits = []
    for page_no, text in pages:
        for h in injection_summary(text or "")["hits"]:
            h["page"] = page_no
            hits.append(h)
    summary = {
        "suspected": bool(hits),
        "hit_count": len(hits),
        "categories": sorted({h["category"] for h in hits}),
        "hits": hits[:10],
    }
    if hits:
        summary["note"] = (
            "Possible instructions to the AI were found. They are passed to the "
            "model as data only. Check these passages before relying on AI output."
        )
        logger.warning("Possible prompt injection in document %s: %d hit(s)",
                       document.id, len(hits))
    return summary


def apply_correction(page: DocumentPage, corrected_text: str, reason: str, user) -> DocumentPage:
    """
    Apply a reviewer correction to a document page.
    Preserves the original text in an ExtractionCorrection record.
    Updates the page's raw_text to the corrected version.
    """
    from .models import ExtractionCorrection

    ExtractionCorrection.objects.create(
        page=page,
        original_text=page.raw_text,
        corrected_text=corrected_text,
        correction_reason=reason,
        corrected_by=user,
    )
    page.raw_text = corrected_text
    page.save(update_fields=["raw_text", "char_count"])
    return page
