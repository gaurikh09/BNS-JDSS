"""
ai.extraction.docx_extractor
──────────────────────────────
Extract text from DOCX and plain-text files.

Behaviour
---------
- DOCX: iterates paragraphs and tables using python-docx.
  Since DOCX files have no hard page boundaries, paragraphs are
  grouped into synthetic 'pages' of approximately PAGE_SIZE characters
  each.  This preserves ordered text and gives downstream code a
  page_number field to reference.
- TXT: reads the file as UTF-8 (with latin-1 fallback) and splits into
  the same synthetic page windows.
- Tables: each cell is appended to the current text block with a tab
  separator.
- Does NOT modify the source file.

Dependencies
------------
    pip install python-docx==1.1.2
"""

import logging
from pathlib import Path
from typing import List

logger = logging.getLogger(__name__)

# Approximate character budget per synthetic page
PAGE_SIZE = 3000


def _chunk_text(text: str, page_size: int = PAGE_SIZE) -> List[str]:
    """Split a long string into chunks of approximately page_size characters."""
    if not text:
        return [""]
    chunks = []
    start = 0
    while start < len(text):
        end = start + page_size
        # Try to break at a paragraph boundary
        if end < len(text):
            newline_pos = text.rfind("\n", start, end)
            if newline_pos > start:
                end = newline_pos + 1
            else:
                # no paragraph break: cut after a danda / full stop / space, never
                # inside a Devanagari word (a cut there splits conjuncts and matras)
                for sep in ("।", ". ", " "):
                    pos = text.rfind(sep, start + page_size // 2, end)
                    if pos > start:
                        end = pos + len(sep)
                        break
        chunks.append(text[start:end])
        start = end
    return chunks


def extract_docx(file_path: str) -> "ExtractionResult":  # noqa: F821
    """
    Extract text from a DOCX file.

    Parameters
    ----------
    file_path : str
        Absolute path to the DOCX file.

    Returns
    -------
    ExtractionResult
    """
    from .models import ExtractionResult, PageResult

    result = ExtractionResult(source_file=file_path, extractor_name="docx_extractor")
    path = Path(file_path)

    if not path.exists():
        result.errors.append(f"File not found: {file_path}")
        return result

    try:
        from docx import Document  # python-docx
    except ImportError:
        result.errors.append(
            "python-docx is not installed. Run: pip install python-docx==1.1.2"
        )
        return result

    try:
        doc = Document(str(path))
    except Exception as exc:
        result.errors.append(f"Could not open DOCX: {exc}")
        return result

    parts: List[str] = []

    # Extract paragraphs
    for para in doc.paragraphs:
        text = para.text.strip()
        if text:
            parts.append(text)

    # Extract tables
    for table in doc.tables:
        for row in table.rows:
            row_texts = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if row_texts:
                parts.append("\t".join(row_texts))

    full_text = "\n".join(parts)

    if not full_text.strip():
        result.errors.append("No text content found in DOCX.")
        result.pages.append(PageResult(page_number=1, text="", error="Empty document."))
        return result

    chunks = _chunk_text(full_text)
    for i, chunk in enumerate(chunks, start=1):
        result.pages.append(PageResult(page_number=i, text=chunk))

    logger.info(
        "DOCX extraction complete: %s  synthetic_pages=%d",
        path.name,
        len(result.pages),
    )
    return result


def extract_txt(file_path: str) -> "ExtractionResult":  # noqa: F821
    """
    Extract text from a plain-text (.txt) file.

    Parameters
    ----------
    file_path : str
        Absolute path to the TXT file.

    Returns
    -------
    ExtractionResult
    """
    from .models import ExtractionResult, PageResult

    result = ExtractionResult(source_file=file_path, extractor_name="txt_extractor")
    path = Path(file_path)

    if not path.exists():
        result.errors.append(f"File not found: {file_path}")
        return result

    try:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            text = path.read_text(encoding="latin-1")
    except Exception as exc:
        result.errors.append(f"Could not read TXT file: {exc}")
        return result

    if not text.strip():
        result.pages.append(PageResult(page_number=1, text="", error="Empty file."))
        return result

    chunks = _chunk_text(text)
    for i, chunk in enumerate(chunks, start=1):
        result.pages.append(PageResult(page_number=i, text=chunk))

    logger.info("TXT extraction complete: %s  synthetic_pages=%d", path.name, len(result.pages))
    return result
