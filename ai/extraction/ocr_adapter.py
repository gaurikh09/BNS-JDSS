"""
ai.extraction.ocr_adapter
──────────────────────────
Optional OCR adapter using EasyOCR.

This module is only activated when USE_OCR=True in Django settings
(or the environment variable is set).  It is deliberately kept as a
separate, optional adapter so the main extraction pipeline works
without EasyOCR installed.

Hardware note
-------------
The development machine has an NVIDIA RTX 4070 Laptop GPU (8 GB VRAM).
EasyOCR can use CUDA automatically when torch detects a CUDA device.

Setup (optional — only needed for scanned documents)
-----------------------------------------------------
    pip install easyocr torch torchvision

Language support
----------------
EasyOCR supports English ('en') and Hindi ('hi') out of the box.
The language list is configurable via OCR_LANGUAGES in settings.

Limitations
-----------
- OCR output must not be treated as proof of document authenticity.
- OCR accuracy depends on scan quality; always preserve original scans.
- This adapter should never be called automatically on every upload;
  it should be triggered only when needs_ocr=True and the user enables it.
"""

import logging
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger(__name__)


def _is_available() -> bool:
    try:
        import easyocr  # noqa: F401
        return True
    except ImportError:
        return False


def ocr_pdf_page(image_bytes: bytes, languages: Optional[List[str]] = None) -> str:
    """
    Run EasyOCR on a single page image (as raw bytes).

    Parameters
    ----------
    image_bytes : bytes
        Raw image bytes (PNG, JPEG, or any format Pillow can open).
    languages : list[str], optional
        EasyOCR language codes. Defaults to ['en'].

    Returns
    -------
    str
        Concatenated OCR text from all detected regions.
    """
    if not _is_available():
        raise RuntimeError(
            "EasyOCR is not installed. "
            "Run: pip install easyocr  (and torch for GPU support). "
            "See docs/model_setup.md for hardware requirements."
        )

    import easyocr
    import numpy as np
    from PIL import Image
    import io

    text, _conf = ocr_image(image_bytes, languages)
    return text


_READERS = {}


def _reader(langs):
    """One EasyOCR reader per language set. Building a reader loads two
    models (and downloads them on first use), so it is done once."""
    import easyocr
    key = tuple(langs)
    if key not in _READERS:
        _READERS[key] = easyocr.Reader(list(langs), gpu=_has_cuda())
    return _READERS[key]


def ocr_image(image_bytes: bytes, languages: Optional[List[str]] = None):
    """OCR one page image. Returns (text, mean confidence or None).
    Lines are kept in reading order: top to bottom, then left to right."""
    import io
    import numpy as np
    from PIL import Image

    reader = _reader(languages or ["en"])
    image = np.array(Image.open(io.BytesIO(image_bytes)).convert("RGB"))
    detections = reader.readtext(image, detail=1, paragraph=False)
    if not detections:
        return "", None
    # Group boxes into lines by their top edge, then sort each line by x
    rows = sorted(detections, key=lambda d: (min(p[1] for p in d[0]), min(p[0] for p in d[0])))
    lines, current, line_y = [], [], None
    for box, txt, _c in rows:
        y = min(p[1] for p in box)
        h = max(p[1] for p in box) - y
        if line_y is not None and y - line_y > max(8, h * 0.6):
            lines.append(current)
            current, line_y = [], None
        if line_y is None:
            line_y = y
        current.append((min(p[0] for p in box), txt))
    lines.append(current)
    text = "\n".join(" ".join(t for _, t in sorted(line)) for line in lines if line)
    conf = float(sum(d[2] for d in detections) / len(detections))
    return text, round(conf, 3)


def ocr_scanned_pdf(file_path: str, languages: Optional[List[str]] = None) -> "ExtractionResult":  # noqa: F821
    """
    Run OCR on every page of a scanned PDF.
    Uses PyMuPDF to render pages as images, then EasyOCR on each image.

    Parameters
    ----------
    file_path : str
        Absolute path to a PDF with no text layer.
    languages : list[str], optional
        EasyOCR language codes.

    Returns
    -------
    ExtractionResult
    """
    from .models import ExtractionResult, PageResult

    result = ExtractionResult(source_file=file_path, extractor_name="ocr_adapter")

    if not _is_available():
        result.errors.append(
            "EasyOCR is not installed. Cannot perform OCR. "
            "Set USE_OCR=False or install easyocr."
        )
        return result

    try:
        import fitz
    except ImportError:
        result.errors.append("PyMuPDF is required for OCR page rendering.")
        return result

    path = Path(file_path)
    if not path.exists():
        result.errors.append(f"File not found: {file_path}")
        return result

    try:
        doc = fitz.open(str(path))
    except Exception as exc:
        result.errors.append(f"Could not open PDF for OCR: {exc}")
        return result

    langs = languages or ["en"]

    for page_index in range(len(doc)):
        page_num = page_index + 1
        page_error = None
        text = ""
        confidence = None

        try:
            fitz_page = doc[page_index]
            # Render at 200 DPI for reasonable OCR quality
            mat = fitz.Matrix(200 / 72, 200 / 72)
            pix = fitz_page.get_pixmap(matrix=mat)
            image_bytes = pix.tobytes("png")
            text, confidence = ocr_image(image_bytes, langs)
        except Exception as exc:
            page_error = f"OCR failed on page {page_num}: {exc}"
            logger.warning("OCR error page %d of %s: %s", page_num, path.name, exc)

        result.pages.append(
            PageResult(
                page_number=page_num,
                text=text,
                confidence=confidence,
                error=page_error,
            )
        )

    doc.close()
    logger.info("OCR complete: %s  pages=%d", path.name, len(result.pages))
    return result


def tesseract_hindi_available() -> bool:
    """True when the Tesseract binary and the `hin` language data are installed."""
    from django.conf import settings
    from .hindi_ocr import tesseract_has_hindi
    cmd = getattr(settings, "TESSERACT_CMD", "") or "tesseract"
    return tesseract_has_hindi(cmd, getattr(settings, "TESSDATA_DIR", ""))


def wants_hindi_ocr(languages) -> bool:
    return "hi" in [str(x).lower() for x in (languages or [])]


def ocr_scanned_pdf_tesseract(file_path: str, lang: str = "hin+eng", dpi: int = 300) -> "ExtractionResult":  # noqa: F821
    """
    OCR every page of a scanned PDF with Tesseract (`hin+eng` by default), so a
    Hindi FIR or complaint without a text layer is read in Devanagari. The
    tessdata folder is TESSDATA_DIR (data/tessdata). Called as a subprocess with
    an argument list, no shell.
    """
    import os
    import subprocess
    from django.conf import settings
    from .hindi_ocr import OCR_TIMEOUT_S, tesseract_args
    from .models import ExtractionResult, PageResult

    result = ExtractionResult(source_file=file_path, extractor_name="ocr_tesseract")
    try:
        import fitz
        doc = fitz.open(str(file_path))
    except Exception as exc:
        result.errors.append(f"Could not open PDF for OCR: {exc}")
        return result
    cmd = getattr(settings, "TESSERACT_CMD", "") or "tesseract"
    args = tesseract_args(cmd, getattr(settings, "TESSDATA_DIR", "")) + [
        "stdin", "stdout", "-l", lang, "--oem", "1", "--psm", "6"]
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    for i in range(len(doc)):
        text, err = "", None
        try:
            png = doc[i].get_pixmap(matrix=fitz.Matrix(dpi / 72, dpi / 72)).tobytes("png")
            r = subprocess.run(args, input=png, capture_output=True, timeout=OCR_TIMEOUT_S, env=env)
            if r.returncode != 0:
                err = f"tesseract failed on page {i + 1}: {r.stderr.decode('utf-8', 'replace')[:200]}"
            else:
                text = r.stdout.decode("utf-8", "replace").strip()
        except Exception as exc:
            err = f"OCR failed on page {i + 1}: {exc}"
        result.pages.append(PageResult(page_number=i + 1, text=text, confidence=None, error=err))
    doc.close()
    logger.info("Tesseract OCR (%s) complete: %s pages=%d", lang, file_path, len(result.pages))
    return result


def _has_cuda() -> bool:
    try:
        import torch
        return torch.cuda.is_available()
    except ImportError:
        return False
