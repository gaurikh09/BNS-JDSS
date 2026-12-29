"""
ai.extraction.extractor
────────────────────────
Dispatcher: detects file type and routes to the correct extractor.

This is the single entry point that documents.services calls.
All extractor modules can be tested independently of this dispatcher.

Supported types
---------------
- application/pdf           → pdf_extractor
- application/vnd.openxmlformats-officedocument.wordprocessingml.document
                            → docx_extractor
- application/msword        → docx_extractor
- text/plain                → docx_extractor.extract_txt
- Unknown / unsupported     → error result

OCR fallback
------------
If the PDF extractor sets needs_ocr=True AND Django settings has USE_OCR=True,
the dispatcher will re-run the file through the OCR adapter.
"""

import logging
import os

from django.conf import settings

from .models import ExtractionResult, PageResult

logger = logging.getLogger(__name__)

# Map MIME type prefixes to extractor function names
_MIME_MAP = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/msword": "docx",
    "text/plain": "txt",
}


def _mime_from_extension(file_path: str) -> str:
    """Fallback MIME detection from file extension."""
    ext = os.path.splitext(file_path)[1].lower()
    return {
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".doc": "application/msword",
        ".txt": "text/plain",
    }.get(ext, "application/octet-stream")


def extract(file_path: str, mime_type: str = "", force_ocr: bool = False) -> ExtractionResult:
    """
    Extract text from a document file.

    Parameters
    ----------
    file_path : str
        Absolute path to the file.
    mime_type : str, optional
        MIME type string. If empty, it will be inferred from the extension.

    Returns
    -------
    ExtractionResult
        Always returns an ExtractionResult; errors are encoded inside it
        rather than raised as exceptions, so the pipeline remains
        fault-tolerant.
    """
    if not mime_type:
        mime_type = _mime_from_extension(file_path)

    # Normalise: strip parameters (e.g. 'text/plain; charset=utf-8' → 'text/plain')
    mime_base = mime_type.split(";")[0].strip().lower()

    extractor_key = _MIME_MAP.get(mime_base)

    if extractor_key is None:
        # Unsupported type — return an informative error result
        result = ExtractionResult(source_file=file_path, extractor_name="unsupported")
        result.errors.append(
            f"Unsupported file type: {mime_base}. "
            "Only PDF, DOCX, DOC, and TXT are currently supported."
        )
        result.pages.append(
            PageResult(
                page_number=1,
                text="",
                error=f"Unsupported file type: {mime_base}",
            )
        )
        return result

    # Dispatch
    if extractor_key == "pdf":
        from .pdf_extractor import extract_pdf
        result = extract_pdf(file_path)

        # OCR fallback for scanned PDFs
        use_ocr = getattr(settings, "USE_OCR", False)
        # force_ocr: a user asked for OCR on this document explicitly
        if force_ocr or (result.needs_ocr and use_ocr):
            logger.info(
                "PDF needs OCR and USE_OCR=True. Running OCR adapter for %s", file_path
            )
            from .ocr_adapter import (
                ocr_scanned_pdf, ocr_scanned_pdf_tesseract, tesseract_hindi_available, wants_hindi_ocr,
            )
            ocr_languages = getattr(settings, "OCR_LANGUAGES", ["en"])
            if wants_hindi_ocr(ocr_languages) and tesseract_hindi_available():
                # Hindi (Devanagari) scans: Tesseract with the `hin` model
                result = ocr_scanned_pdf_tesseract(file_path, lang="hin+eng")
            else:
                result = ocr_scanned_pdf(file_path, languages=ocr_languages)

    elif extractor_key == "docx":
        from .docx_extractor import extract_docx
        result = extract_docx(file_path)

    elif extractor_key == "txt":
        from .docx_extractor import extract_txt
        result = extract_txt(file_path)

    else:
        # Should never happen given the guard above
        result = ExtractionResult(source_file=file_path)
        result.errors.append(f"Internal routing error for mime: {mime_base}")

    return result
