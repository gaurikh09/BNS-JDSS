"""
tests/test_legal_ner.py
────────────────────────
Rule-based legal NER. Pure Python, no models.

Run:
    pytest tests/test_legal_ner.py -v
"""

import pytest

from ai.extraction.legal_ner import extract_entities, extract_provisions


def labels(text, label):
    return [e for e in extract_entities(text, use_model=False) if e.label == label]


class TestProvisions:
    def test_section_with_subsection_and_act(self):
        (e,) = labels("charged under Section 115(2) BNS", "LEGAL_PROVISION")
        assert e.normalized == {"act": "BNS", "section": "115", "subsection": "(2)"}

    def test_several_sections_one_phrase(self):
        found = extract_provisions("Sections 303 and 304 of the Bharatiya Nyaya Sanhita, 2023")
        assert [(p["act"], p["section"]) for p in found] == [("BNS", "303"), ("BNS", "304")]

    def test_comma_separated_list(self):
        found = extract_provisions("under sections 303, 304 and 305 BNS")
        assert [p["section"] for p in found] == ["303", "304", "305"]

    def test_short_forms(self):
        assert extract_provisions("u/s 118 BNSS")[0]["act"] == "BNSS"
        assert extract_provisions("s. 63 BSA")[0]["act"] == "BSA"
        assert extract_provisions("Sec. 302 IPC")[0]["act"] == "IPC"

    def test_act_before_section(self):
        assert extract_provisions("BNS Section 303")[0]["section"] == "303"

    def test_act_may_be_absent(self):
        (p,) = extract_provisions("Section 99 applies")
        assert p["act"] is None and p["section"] == "99"

    def test_article_of_constitution(self):
        (p,) = extract_provisions("violates Article 21 of the Constitution")
        assert p["act"] == "CONSTITUTION" and p["section"] == "21"

    def test_repeated_citation_is_listed_once(self):
        assert len(extract_provisions("Section 303 BNS ... again Section 303 BNS")) == 1

    def test_plain_numbers_are_not_provisions(self):
        assert extract_provisions("he paid 303 rupees on 5 occasions") == []


class TestDates:
    @pytest.mark.parametrize("text,iso", [
        ("on 2024-03-24", "2024-03-24"),
        ("on 24 March 2024", "2024-03-24"),
        ("on 24th March, 2024", "2024-03-24"),
        ("on March 24, 2024", "2024-03-24"),
        ("on 24/03/2024", "2024-03-24"),
    ])
    def test_formats(self, text, iso):
        (e,) = labels(text, "DATE")
        assert e.normalized["iso"] == iso

    def test_impossible_date_is_ignored(self):
        assert labels("on 31/02/2024", "DATE") == []


class TestCaseNumbers:
    def test_fir_number(self):
        (e,) = labels("FIR No. SYN/2024/001 was registered", "CASE_NUMBER")
        assert e.normalized["number"] == "SYN/2024/001"

    def test_reported_citations(self):
        cites = [e.normalized["citation"] for e in labels("see (2019) 5 SCC 1 and AIR 2020 SC 123", "CASE_NUMBER")]
        assert cites == ["(2019) 5 SCC 1", "AIR 2020 SC 123"]


class TestOtherEntities:
    def test_exhibit_and_witness_references(self):
        text = "Exhibit P-1 was produced and PW-2 deposed; Ex. D3 is disputed"
        assert [e.text for e in labels(text, "EVIDENCE_REFERENCE")] == ["Exhibit P-1", "Ex. D3"]
        assert [e.text for e in labels(text, "WITNESS_REFERENCE")] == ["PW-2"]

    def test_police_station_and_court(self):
        orgs = [e.text for e in labels("Sadar Bazar Police Station; the Sessions Court", "ORGANIZATION")]
        assert "Sadar Bazar Police Station" in orgs and "Sessions Court" in orgs

    def test_police_station_label_is_not_an_entity(self):
        assert labels("Police Station: Sadar Bazar", "ORGANIZATION") == []

    def test_person_after_title_or_label(self):
        text = "Mr. Dinesh Agarwal called SI Verma. Reported by : Meena Kapoor (Synthetic)"
        names = {e.text for e in labels(text, "PERSON")}
        assert {"Dinesh Agarwal", "Verma", "Meena Kapoor"} <= names

    def test_person_after_role_and_identification_phrases(self):
        text = "The accused Arjun Reddy denies it. I later identified as Ravi Nair the man."
        names = {e.text for e in labels(text, "PERSON")}
        assert {"Arjun Reddy", "Ravi Nair"} <= names

    def test_name_does_not_run_across_a_line_break(self):
        names = {e.text for e in labels("SI Agarwal\nDate: 2024-03-24", "PERSON")}
        assert names == {"Agarwal"}

    def test_sentence_starters_are_not_names(self):
        assert labels("The accused The court agreed", "PERSON") == []


class TestGeneral:
    def test_empty_text(self):
        assert extract_entities("") == []
        assert extract_entities("   \n") == []

    def test_entities_are_ordered_and_have_spans(self):
        text = "Section 303 BNS on 2024-03-24"
        ents = extract_entities(text, use_model=False)
        assert [e.start for e in ents] == sorted(e.start for e in ents)
        assert all(text[e.start:e.end].strip() for e in ents)

    def test_model_layer_is_off_without_a_model_setting(self, settings):
        settings.NER_MODEL = ""
        assert all(e.source == "rule" for e in extract_entities("Mr. Rao met Sessions Court"))
