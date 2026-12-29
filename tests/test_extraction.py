"""
tests/test_extraction.py
─────────────────────────
Unit tests for the AI extraction layer.
These tests have NO Django dependency — they exercise pure Python modules.

Run:
    pytest tests/test_extraction.py -v
"""

import os
import sys
import tempfile
from pathlib import Path

import pytest

# Ensure the project root is on the path so ai/ is importable
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# ── Helpers ───────────────────────────────────────────────────────────

def write_temp_txt(content: str, suffix: str = ".txt") -> str:
    """Write content to a temp file and return its path."""
    tmp = tempfile.NamedTemporaryFile(
        mode="w", suffix=suffix, delete=False, encoding="utf-8"
    )
    tmp.write(content)
    tmp.close()
    return tmp.name


# ── TXT extractor tests ───────────────────────────────────────────────

class TestTxtExtractor:
    def test_basic_extraction(self):
        """TXT extractor should return at least one page with the file content."""
        from ai.extraction.docx_extractor import extract_txt

        text = "This is a test document.\nIt has two lines."
        path = write_temp_txt(text)
        try:
            result = extract_txt(path)
            assert result.page_count >= 1
            combined = " ".join(p.text for p in result.pages)
            assert "test document" in combined
            assert not result.needs_ocr
        finally:
            os.unlink(path)

    def test_empty_file(self):
        """Empty TXT file should produce an error note, not crash."""
        from ai.extraction.docx_extractor import extract_txt

        path = write_temp_txt("")
        try:
            result = extract_txt(path)
            assert result.page_count >= 1
            assert result.pages[0].error is not None or result.pages[0].text == ""
        finally:
            os.unlink(path)

    def test_large_file_chunked(self):
        """A large text file should be split into multiple synthetic pages."""
        from ai.extraction.docx_extractor import extract_txt, PAGE_SIZE

        # Create content larger than PAGE_SIZE
        text = "Word sentence. " * (PAGE_SIZE // 10)
        path = write_temp_txt(text)
        try:
            result = extract_txt(path)
            assert result.page_count > 1, "Large file should produce multiple pages"
        finally:
            os.unlink(path)

    def test_file_not_found(self):
        """Missing file should return an error result, not raise."""
        from ai.extraction.docx_extractor import extract_txt

        result = extract_txt("/nonexistent/path/fake.txt")
        assert len(result.errors) > 0
        assert result.page_count == 0

    def test_unicode_content(self):
        """Unicode (Hindi / Devanagari) content should be handled."""
        from ai.extraction.docx_extractor import extract_txt

        text = "यह एक परीक्षण दस्तावेज़ है। This is a test."
        path = write_temp_txt(text)
        try:
            result = extract_txt(path)
            combined = " ".join(p.text for p in result.pages)
            assert "परीक्षण" in combined
        finally:
            os.unlink(path)


# ── PDF extractor tests ────────────────────────────────────────────────

class TestPdfExtractor:
    def test_missing_file(self):
        """Missing PDF should return error result without raising."""
        from ai.extraction.pdf_extractor import extract_pdf

        result = extract_pdf("/nonexistent/path/fake.pdf")
        assert len(result.errors) > 0
        assert result.page_count == 0

    def test_real_pdf_if_pymupdf_available(self, tmp_path):
        """
        If PyMuPDF is installed, create a minimal PDF in memory and extract it.
        Skipped if PyMuPDF is not available.
        """
        pytest.importorskip("fitz", reason="PyMuPDF not installed — skipping PDF test")
        import fitz

        # Create a minimal single-page PDF with known text
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 72), "BNS-JDSS PDF extraction test page.")
        pdf_path = str(tmp_path / "test_doc.pdf")
        doc.save(pdf_path)
        doc.close()

        from ai.extraction.pdf_extractor import extract_pdf
        result = extract_pdf(pdf_path)

        assert result.page_count == 1
        assert "BNS-JDSS" in result.pages[0].text
        assert not result.needs_ocr
        assert result.extractor_name == "pdf_extractor"

    def test_needs_ocr_flag(self, tmp_path):
        """A PDF with no text layer should set needs_ocr=True."""
        pytest.importorskip("fitz", reason="PyMuPDF not installed — skipping PDF test")
        import fitz

        # Create a page with no text (blank page simulates image-only PDF)
        doc = fitz.open()
        doc.new_page()  # empty page — no text inserted
        pdf_path = str(tmp_path / "blank.pdf")
        doc.save(pdf_path)
        doc.close()

        from ai.extraction.pdf_extractor import extract_pdf
        result = extract_pdf(pdf_path)

        assert result.needs_ocr is True


# ── DOCX extractor tests ───────────────────────────────────────────────

class TestDocxExtractor:
    def test_real_docx_if_python_docx_available(self, tmp_path):
        """
        If python-docx is installed, create a DOCX and extract it.
        Skipped if python-docx is not available.
        """
        pytest.importorskip("docx", reason="python-docx not installed — skipping DOCX test")
        from docx import Document

        doc = Document()
        doc.add_paragraph("BNS-JDSS DOCX extraction test.")
        doc.add_paragraph("Section 303 BNS: Theft provision reference (synthetic).")
        docx_path = str(tmp_path / "test_doc.docx")
        doc.save(docx_path)

        from ai.extraction.docx_extractor import extract_docx
        result = extract_docx(docx_path)

        assert result.page_count >= 1
        combined = " ".join(p.text for p in result.pages)
        assert "BNS-JDSS DOCX" in combined
        assert not result.needs_ocr

    def test_missing_file(self):
        """Missing DOCX should return error result without raising."""
        from ai.extraction.docx_extractor import extract_docx

        result = extract_docx("/nonexistent/path/fake.docx")
        assert len(result.errors) > 0
        assert result.page_count == 0


# ── Dispatcher tests ──────────────────────────────────────────────────

class TestExtractorDispatcher:
    def test_txt_dispatched_correctly(self, tmp_path):
        """Dispatcher should route .txt files to the txt extractor."""
        # We need Django settings for the OCR flag check; mock minimally
        import django
        os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")
        try:
            django.setup()
        except RuntimeError:
            pass  # already set up

        path = tmp_path / "dispatch_test.txt"
        path.write_text("Dispatch test content.", encoding="utf-8")

        from ai.extraction.extractor import extract
        result = extract(str(path), mime_type="text/plain")

        assert result.page_count >= 1
        assert result.extractor_name == "txt_extractor"
        assert "Dispatch test" in result.pages[0].text

    def test_unsupported_mime(self, tmp_path):
        """Dispatcher should return an error result for unsupported file types."""
        import django
        os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")
        try:
            django.setup()
        except RuntimeError:
            pass

        path = tmp_path / "file.xyz"
        path.write_text("content", encoding="utf-8")

        from ai.extraction.extractor import extract
        result = extract(str(path), mime_type="application/x-unknown")

        assert len(result.errors) > 0
        assert "Unsupported" in result.errors[0]

    def test_pdf_dispatched_if_available(self, tmp_path):
        """Dispatcher should route .pdf files to the pdf extractor."""
        pytest.importorskip("fitz", reason="PyMuPDF not installed")
        import fitz, django

        os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")
        try:
            django.setup()
        except RuntimeError:
            pass

        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 72), "Dispatcher PDF test.")
        pdf_path = str(tmp_path / "dispatch.pdf")
        doc.save(pdf_path)
        doc.close()

        from ai.extraction.extractor import extract
        result = extract(pdf_path, mime_type="application/pdf")

        assert result.extractor_name == "pdf_extractor"
        assert "Dispatcher PDF test" in result.pages[0].text


# ── ExtractionResult dataclass tests ─────────────────────────────────

class TestExtractionResultModel:
    def test_page_count(self):
        from ai.extraction.models import ExtractionResult, PageResult

        r = ExtractionResult()
        assert r.page_count == 0

        r.pages = [PageResult(1, "hello"), PageResult(2, "world")]
        assert r.page_count == 2

    def test_total_chars(self):
        from ai.extraction.models import ExtractionResult, PageResult

        r = ExtractionResult(pages=[PageResult(1, "abc"), PageResult(2, "de")])
        assert r.total_chars == 5

    def test_is_successful(self):
        from ai.extraction.models import ExtractionResult, PageResult

        r = ExtractionResult(pages=[PageResult(1, "text")], needs_ocr=False)
        assert r.is_successful is True

        r.needs_ocr = True
        assert r.is_successful is False

        r2 = ExtractionResult()
        assert r2.is_successful is False
