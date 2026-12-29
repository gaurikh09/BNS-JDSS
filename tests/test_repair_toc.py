"""
tests/test_repair_toc.py
─────────────────────────
Section-boundary rules used to repair sections from the annotated BNSS PDF.
Pure text, no PDF and no database writes.

Run:
    pytest tests/test_repair_toc.py -v
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import repair_toc_sections as rt  # noqa: E402


def _offsets(text):
    return [(0, 30)]  # whole text on one page


BNSS_TEXT = (
    "Summons\n61. Form of summons.\n64. Summons how served.\n"            # comparison table
    "64. [62 CrPC] SUMMONS HOW SERVED     \n(1) Every summons shall be served by a police officer.\n"
    "(2) The summons shall be served personally.\n"
    "65. Service of summons on corporate bodies\n"                          # table line, mixed case
    "65. [63 CrPC] SERVICE OF SUMMONS ON CORPORATE BODIES12\n(1) Service of a summons on a company.\n"
)


class TestCaps:
    def test_mostly_caps(self):
        assert rt._mostly_caps("SUMMONS HOW SERVED")
        assert rt._mostly_caps("POLICE OFFICER’S POWER TO INVESTIGATE CASE186")
        assert not rt._mostly_caps("Summons how served.")
        assert not rt._mostly_caps("12")


class TestBnssFinder:
    def test_skips_table_lines_and_finds_the_body(self):
        rec = rt.find_bnss_section(BNSS_TEXT, _offsets(BNSS_TEXT), 64)
        assert rec["heading"] == "SUMMONS HOW SERVED"
        assert rec["statutory_text"].startswith("(1) Every summons")
        assert "(2) The summons shall be served personally." in rec["statutory_text"]

    def test_body_ends_at_the_next_capitalised_section(self):
        rec = rt.find_bnss_section(BNSS_TEXT, _offsets(BNSS_TEXT), 64)
        assert rec["boundary_found"] is True
        assert "SERVICE OF SUMMONS ON CORPORATE BODIES" not in rec["statutory_text"]
        assert "Service of a summons on a company" not in rec["statutory_text"]

    def test_footnote_number_is_stripped_from_heading(self):
        rec = rt.find_bnss_section(BNSS_TEXT, _offsets(BNSS_TEXT), 65)
        assert rec["heading"] == "SERVICE OF SUMMONS ON CORPORATE BODIES"

    def test_last_section_without_a_next_one_is_flagged(self):
        rec = rt.find_bnss_section(BNSS_TEXT, _offsets(BNSS_TEXT), 65)
        assert rec["boundary_found"] is False

    def test_missing_section(self):
        assert rt.find_bnss_section(BNSS_TEXT, _offsets(BNSS_TEXT), 99) is None


class TestTables:
    def test_cut_at_comparison_table_rows(self):
        body = "(1) If a person escapes, he may be pursued.\n58 Person arrested not to be detained\n59 Police to report apprehensions\n"
        assert rt.cut_tables(body) == "(1) If a person escapes, he may be pursued."

    def test_cut_at_chapter_line_and_table_header(self):
        assert rt.cut_tables("text one\nCHAPTER VI\nPROCESSES") == "text one"
        assert rt.cut_tables("text two\nCode OF CRIMINAL PROCEDURE  BHARATIYA") == "text two"

    def test_single_numbered_line_is_kept(self):
        body = "(1) Whoever does it.\n12 months imprisonment may follow\n(2) Second clause."
        assert rt.cut_tables(body) == body

    def test_has_table_text(self):
        table = "a\n58 Person arrested not\n59 Police to report\n60 Discharge of person\n"
        assert rt.has_table_text(table)
        assert rt.has_table_text("body\n63. [61 CrPC] FORM OF SUMMONS")
        assert not rt.has_table_text("(1) Whoever commits theft.\n(2) Punishment.")


class TestSuspect:
    def _s(self, text, page):
        import types
        return types.SimpleNamespace(statutory_text=text, page_start=page)

    def test_rules(self):
        body = "(1) Whoever commits the offence shall be punished with imprisonment."
        assert not rt.is_suspect(self._s(body, 50), body_page=16)
        assert rt.is_suspect(self._s(body, 7), body_page=16)                    # before the body
        assert rt.is_suspect(self._s("short", 50), body_page=16)                 # too short
        assert rt.is_suspect(self._s("x" * 40000, 50), body_page=16)             # run-on
        assert rt.is_suspect(self._s("120. Voluntarily causing hurt to extort confession,"
                                     " or to compel restoration of property.", 50), body_page=16)
