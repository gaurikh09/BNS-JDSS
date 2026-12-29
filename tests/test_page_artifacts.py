"""
tests/test_page_artifacts.py
─────────────────────────────
Rules for removing page numbers and running headers from extracted text.
Pure Python, no database.

Run:
    pytest tests/test_page_artifacts.py -v
"""

from ai.extraction.page_artifacts import clean_page_artifacts

HEADER = "THE BHARATIYA NAGARIK SURAKSHA SANHITA, 2023"


class TestBnsBsaPageNumbers:
    def test_page_number_in_the_sections_page_range_is_removed(self):
        text = "line one \n23 \nline two"
        assert clean_page_artifacts(text, 22, 24) == "line one \nline two"

    def test_number_outside_the_page_range_is_kept(self):
        text = "(a) first\n7\n(b) second"
        assert clean_page_artifacts(text, 22, 24) == text

    def test_without_page_range_numbers_are_kept(self):
        assert clean_page_artifacts("a\n23\nb") == "a\n23\nb"

    def test_numbers_inside_a_line_are_kept(self):
        text = "imprisonment for 23 years\nsection 24 applies"
        assert clean_page_artifacts(text, 22, 25) == text


class TestBnssRunningHeader:
    def test_header_and_the_number_above_it_are_removed(self):
        text = f"text before\n\n61\n{HEADER}\ntext after"
        assert clean_page_artifacts(text) == "text before\n\ntext after"

    def test_printed_page_number_need_not_match_the_pdf_page(self):
        # Printed page 61 on PDF pages 84 to 85
        text = f"a\n61\n{HEADER}\nb"
        assert clean_page_artifacts(text, 84, 85) == "a\nb"

    def test_header_without_a_number_is_removed_alone(self):
        assert clean_page_artifacts(f"a\n{HEADER}\nb") == "a\nb"

    def test_header_must_match_exactly(self):
        text = "This Act may be called the Bharatiya Nagarik Suraksha Sanhita, 2023."
        assert clean_page_artifacts(text) == text

    def test_number_not_followed_by_header_is_kept(self):
        text = "a\n61\nSECTIONS\nb"
        assert clean_page_artifacts(text) == text

    def test_other_acts_headers(self):
        for h in ("THE BHARATIYA NYAYA SANHITA, 2023", "THE BHARATIYA SAKSHYA ADHINIYAM, 2023"):
            assert clean_page_artifacts(f"a\n5\n{h}\nb") == "a\nb"


class TestEdges:
    def test_empty_and_none_like(self):
        assert clean_page_artifacts("") == ""

    def test_text_without_artifacts_is_returned_unchanged(self):
        text = "Whoever commits theft shall be punished.\n(2) Another clause."
        assert clean_page_artifacts(text, 3, 4) == text

    def test_statutory_wording_is_never_altered(self):
        text = "(1) Whoever,  intending to take \ndishonestly any property\n24\nout of possession, commits theft."
        out = clean_page_artifacts(text, 23, 25)
        assert out == "(1) Whoever,  intending to take \ndishonestly any property\nout of possession, commits theft."
