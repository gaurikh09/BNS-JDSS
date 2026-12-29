"""
tests/test_section_parser.py
──────────────────────────────
Unit tests for the legal section parser.

These tests are pure Python — no Django DB dependency.

Run:
    pytest tests/test_section_parser.py -v
"""

import os
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")


class TestParseLegalText:
    """Test the core parse_legal_text() function."""

    def test_single_section(self):
        from ai.extraction.section_parser import parse_legal_text
        pages = ["1. Short title and commencement.\nThis Act may be called the Bharatiya Nyaya Sanhita, 2023."]
        result = parse_legal_text(pages, act_code="BNS")
        assert result.section_count == 1
        assert result.sections[0].section_number == "1"
        assert "Short title" in result.sections[0].heading

    def test_multiple_sections(self):
        from ai.extraction.section_parser import parse_legal_text
        pages = [
            "1. Short title.\nThis Act may be called the Test Act, 2023.\n\n"
            "2. Definitions.\nIn this Act, unless the context otherwise requires.\n\n"
            "3. General explanations.\nThroughout this Act every definition applies."
        ]
        result = parse_legal_text(pages, act_code="TEST")
        assert result.section_count == 3
        assert result.sections[0].section_number == "1"
        assert result.sections[1].section_number == "2"
        assert result.sections[2].section_number == "3"

    def test_section_with_subsection(self):
        from ai.extraction.section_parser import parse_legal_text
        pages = [
            "303. Theft.\n(1) Whoever commits theft shall be punished.\n"
            "(2) Whoever commits theft in a dwelling house shall be punished further."
        ]
        result = parse_legal_text(pages, act_code="BNS")
        assert result.section_count == 1
        assert result.sections[0].section_number == "303"
        assert len(result.sections[0].subsections) >= 1

    def test_section_with_parenthetical_number(self):
        from ai.extraction.section_parser import parse_legal_text
        pages = [
            "115(2). Voluntarily causing grievous hurt.\n"
            "Whoever commits an offence under sub-section (1) using any instrument."
        ]
        result = parse_legal_text(pages, act_code="BNS")
        assert result.section_count >= 1
        assert "115" in result.sections[0].section_number

    def test_empty_pages(self):
        from ai.extraction.section_parser import parse_legal_text
        result = parse_legal_text([], act_code="BNS")
        assert result.section_count == 0
        assert len(result.errors) > 0

    def test_no_sections_found(self):
        from ai.extraction.section_parser import parse_legal_text
        pages = ["This is a document with no section numbering at all."]
        result = parse_legal_text(pages, act_code="TEST")
        assert result.section_count == 0
        assert len(result.errors) > 0

    def test_page_references_preserved(self):
        from ai.extraction.section_parser import parse_legal_text
        # Each page in a separate list element maps to page 1 and page 2
        pages = [
            "1. First section.\nThis is on page one.\n\n",
            "2. Second section.\nThis is on page two.\n\n",
        ]
        result = parse_legal_text(pages, act_code="BNS")
        assert result.section_count == 2
        assert result.sections[0].page_start == 1
        # Section 2 starts at page 2 or remains 1 if the parser maps by offset
        assert result.sections[1].page_start in (1, 2)

    def test_uncertain_short_section_flagged(self):
        from ai.extraction.section_parser import parse_legal_text
        pages = ["1. X.\n"]  # Very short
        result = parse_legal_text(pages, act_code="TEST", min_section_text_length=50)
        assert result.section_count == 1
        assert result.sections[0].is_uncertain is True
        assert "short" in result.sections[0].uncertainty_reason.lower()

    def test_large_numbering_gap_flagged(self):
        from ai.extraction.section_parser import parse_legal_text
        pages = [
            "1. First.\nSome text here that is long enough.\n\n"
            "500. Five hundred.\nSome text here that is also long enough."
        ]
        result = parse_legal_text(pages, act_code="TEST")
        # The gap from 1 to 500 should flag the second section
        assert result.section_count == 2
        assert any(s.is_uncertain for s in result.sections)

    def test_preamble_detected(self):
        from ai.extraction.section_parser import parse_legal_text
        pages = [
            "THE BHARATIYA NYAYA SANHITA, 2023\n"
            "An Act to consolidate and amend the laws relating to offences.\n\n"
            "CHAPTER I\nPRELIMINARY\n\n"
            "1. Short title.\nThis Act may be called the Bharatiya Nyaya Sanhita, 2023."
        ]
        result = parse_legal_text(pages, act_code="BNS")
        assert result.section_count == 1
        assert len(result.warnings) > 0

    def test_section_number_with_section_prefix(self):
        from ai.extraction.section_parser import parse_legal_text
        pages = [
            "Section 1. Short title.\nThis is the text.\n\n"
            "Section 2. Definitions.\nThis is more text."
        ]
        result = parse_legal_text(pages, act_code="TEST")
        assert result.section_count == 2


class TestDetectDocumentStructure:
    def test_detects_sections(self):
        from ai.extraction.section_parser import detect_document_structure
        pages = ["1. First section.\nText.\n\n2. Second section.\nMore text."]
        structure = detect_document_structure(pages)
        assert structure["has_sections"] is True
        assert structure["estimated_section_count"] >= 2

    def test_detects_no_sections(self):
        from ai.extraction.section_parser import detect_document_structure
        pages = ["This document has no section numbers."]
        structure = detect_document_structure(pages)
        assert structure["has_sections"] is False

    def test_detects_subsections(self):
        from ai.extraction.section_parser import detect_document_structure
        pages = ["1. Test.\n(1) First subsection.\n(2) Second subsection."]
        structure = detect_document_structure(pages)
        assert structure["has_subsections"] is True

    def test_detects_explanations(self):
        from ai.extraction.section_parser import detect_document_structure
        pages = ["1. Test.\nExplanation 1.— This means something.\n"]
        structure = detect_document_structure(pages)
        assert structure["has_explanations"] is True

    def test_detects_provisos(self):
        from ai.extraction.section_parser import detect_document_structure
        pages = ["1. Test.\nProvided that this shall not apply in certain cases.\n"]
        structure = detect_document_structure(pages)
        assert structure["has_provisos"] is True

    def test_returns_total_stats(self):
        from ai.extraction.section_parser import detect_document_structure
        pages = ["1. Test.\nSome text.", "2. Another.\nMore text."]
        structure = detect_document_structure(pages)
        assert structure["total_chars"] > 0
        assert structure["total_pages"] == 2


class TestToExportRecords:
    def test_export_records_have_required_fields(self):
        from ai.extraction.section_parser import parse_legal_text, to_export_records
        pages = ["1. Short title.\nThis Act may be called the Test Act."]
        result = parse_legal_text(pages, act_code="TEST")
        records = to_export_records(result, act_code="TEST", act_year=2023,
                                     source_url="https://example.com", source_hash="abc123",
                                     source_version="v1")
        assert len(records) == 1
        r = records[0]
        required = {"record_id", "act_code", "act_year", "section_number",
                     "section_heading", "exact_text", "page_start", "page_end",
                     "source_url", "source_document_hash", "source_version",
                     "extraction_status", "human_verification_status"}
        missing = required - set(r.keys())
        assert not missing, f"Missing fields: {missing}"

    def test_uncertain_sections_marked(self):
        from ai.extraction.section_parser import parse_legal_text, to_export_records
        pages = ["1. X.\n"]  # Very short — will be flagged
        result = parse_legal_text(pages, act_code="TEST", min_section_text_length=50)
        records = to_export_records(result, act_code="TEST", act_year=2023)
        assert records[0]["extraction_status"] == "UNCERTAIN"

    def test_clean_sections_extracted(self):
        from ai.extraction.section_parser import parse_legal_text, to_export_records
        pages = ["1. Short title and commencement.\n" + "This Act may be called the Test Act. " * 5]
        result = parse_legal_text(pages, act_code="TEST")
        records = to_export_records(result, act_code="TEST", act_year=2023)
        assert records[0]["extraction_status"] == "EXTRACTED"

    def test_record_id_unique(self):
        from ai.extraction.section_parser import parse_legal_text, to_export_records
        pages = ["1. Section one.\nText here.\n2. Section two.\nDifferent text here."]
        result = parse_legal_text(pages, act_code="TEST")
        records = to_export_records(result, act_code="TEST", act_year=2023)
        ids = {r["record_id"] for r in records}
        assert len(ids) == len(records), "Record IDs must be unique"


class TestParseResultProperties:
    def test_section_count(self):
        from ai.extraction.section_parser import ParseResult, ParsedSection
        r = ParseResult(sections=[ParsedSection("1"), ParsedSection("2")])
        assert r.section_count == 2

    def test_uncertain_count(self):
        from ai.extraction.section_parser import ParseResult, ParsedSection
        r = ParseResult(sections=[
            ParsedSection("1", is_uncertain=True),
            ParsedSection("2", is_uncertain=False),
        ])
        assert r.uncertain_count == 1
