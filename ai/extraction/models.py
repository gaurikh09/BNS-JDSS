"""
ai.extraction.models
─────────────────────
Dataclasses representing the output of the extraction pipeline.
These are plain Python objects with no Django dependency so that
extractors can be tested independently of the database.
"""

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class PageResult:
    """
    Extracted content for a single page (PDF) or logical block (DOCX/TXT).

    Attributes
    ----------
    page_number : int
        1-indexed page or block number.
    text : str
        Extracted text.  May be empty if the page has no text layer.
    confidence : float or None
        OCR confidence score (0.0–1.0) for scanned pages; None for
        digital text where confidence is implicitly 1.0.
    error : str or None
        Description of any error that occurred on this specific page.
    """

    page_number: int
    text: str = ""
    confidence: Optional[float] = None
    error: Optional[str] = None


@dataclass
class ExtractionResult:
    """
    Result of running the full extraction pipeline on one document.

    Attributes
    ----------
    pages : list[PageResult]
        One entry per page / block.
    errors : list[str]
        Document-level errors (not page-level).
    needs_ocr : bool
        True when the document appears to have no text layer and OCR
        would be required to extract content.
    source_file : str
        Absolute path to the file that was processed.
    extractor_name : str
        Name of the extractor module that handled this file
        (e.g. 'pdf_extractor', 'docx_extractor').
    """

    pages: List[PageResult] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    needs_ocr: bool = False
    source_file: str = ""
    extractor_name: str = ""

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def total_chars(self) -> int:
        return sum(len(p.text) for p in self.pages)

    @property
    def is_successful(self) -> bool:
        return bool(self.pages) and not self.needs_ocr
