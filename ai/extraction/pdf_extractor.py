"""
ai.extraction.pdf_extractor
────────────────────────────
Extract text from digital PDF files using PyMuPDF (fitz).

Behaviour
---------
- Iterates every page and calls page.get_text("text").
- If a page returns an empty string, it is marked as has_text=False
  and recorded as a potential image-only page.
- If ALL pages are empty, needs_ocr is set True on the result.
- Does NOT modify the source file.
- Does NOT perform OCR (that is the ocr_adapter's responsibility).

Dependencies
------------
    pip install PyMuPDF==1.24.5
"""

import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


def extract_pdf(file_path: str) -> "ExtractionResult":  # noqa: F821
    """
    Extract text from a PDF file page by page.

    Parameters
    ----------
    file_path : str
        Absolute path to the PDF file.

    Returns
    -------
    ExtractionResult
        Populated dataclass with one PageResult per PDF page.
    """
    from .models import ExtractionResult, PageResult

    result = ExtractionResult(source_file=file_path, extractor_name="pdf_extractor")
    path = Path(file_path)

    if not path.exists():
        result.errors.append(f"File not found: {file_path}")
        return result

    try:
        import fitz  # PyMuPDF
    except ImportError:
        result.errors.append(
            "PyMuPDF is not installed. Run: pip install PyMuPDF==1.24.5"
        )
        return result

    try:
        doc = fitz.open(str(path))
    except Exception as exc:
        result.errors.append(f"Could not open PDF: {exc}")
        return result

    text_found = False

    for page_index in range(len(doc)):
        page_num = page_index + 1  # 1-indexed
        page_error: Optional[str] = None
        text = ""

        try:
            page = doc[page_index]
            text = page.get_text("text")  # returns unicode string
            if text.strip():
                text_found = True
        except Exception as exc:
            page_error = f"Error extracting page {page_num}: {exc}"
            logger.warning("PDF extraction error on page %d of %s: %s", page_num, path.name, exc)

        result.pages.append(
            PageResult(
                page_number=page_num,
                text=text,
                confidence=None,  # digital PDF; no OCR confidence
                error=page_error,
            )
        )

    doc.close()

    if not text_found and len(result.pages) > 0:
        result.needs_ocr = True
        result.errors.append(
            "No text layer found in any page. "
            "This may be a scanned document requiring OCR."
        )

    logger.info(
        "PDF extraction complete: %s  pages=%d  needs_ocr=%s",
        path.name,
        len(result.pages),
        result.needs_ocr,
    )
    return result
