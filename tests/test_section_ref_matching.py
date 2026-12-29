"""
tests/test_section_ref_matching.py
───────────────────────────────────
Mapping the section references an LLM cites to the retrieved sections.

Run:
    pytest tests/test_section_ref_matching.py -v
"""

from apps.analysis.services import match_section_refs

RETRIEVED = [
    {"act_code": "BNS", "reference": "Section 303, Bharatiya Nyaya Sanhita, 2023", "object_id": 1},
    {"act_code": "BNS", "reference": "Section 115, Bharatiya Nyaya Sanhita, 2023", "object_id": 2},
    {"act_code": "BNSS", "reference": "Section 35, Bharatiya Nagarik Suraksha Sanhita, 2023", "object_id": 3},
    {"act_code": "BSA", "reference": "Section 35, Bharatiya Sakshya Adhiniyam, 2023", "object_id": 4},
]
REF_MAP = {r["reference"]: {"type": "section", "id": r["object_id"], "passage": "", "url": "",
                            "verified": False} for r in RETRIEVED}


def ids(refs):
    return [r["id"] for r in refs]


def test_short_form_matches_by_act_and_number():
    assert ids(match_section_refs(["BNS s.303"], RETRIEVED, REF_MAP)) == [1]


def test_other_formats():
    assert ids(match_section_refs(["Section 115(2) BNS"], RETRIEVED, REF_MAP)) == [2]
    assert ids(match_section_refs(["s. 35 BNSS"], RETRIEVED, REF_MAP)) == [3]


def test_exact_full_reference_still_works():
    assert ids(match_section_refs(["Section 303, Bharatiya Nyaya Sanhita, 2023"], RETRIEVED, REF_MAP)) == [1]


def test_number_without_act_only_when_unambiguous():
    assert ids(match_section_refs(["s.303"], RETRIEVED, REF_MAP)) == [1]
    # 35 exists in BNSS and BSA, so it is not guessed
    (ref,) = match_section_refs(["s.35"], RETRIEVED, REF_MAP)
    assert ref["id"] is None and ref["not_retrieved"] is True


def test_section_not_retrieved_is_flagged_not_dropped():
    (ref,) = match_section_refs(["BNS s.999"], RETRIEVED, REF_MAP)
    assert ref["id"] is None and ref["not_retrieved"] is True and ref["cited_as"] == "BNS s.999"


def test_wrong_act_is_not_matched():
    (ref,) = match_section_refs(["BSA s.303"], RETRIEVED, REF_MAP)
    assert ref["not_retrieved"] is True


def test_duplicates_are_listed_once():
    assert ids(match_section_refs(["BNS s.303", "Section 303 BNS"], RETRIEVED, REF_MAP)) == [1]


def test_nothing_cited():
    assert match_section_refs([], RETRIEVED, REF_MAP) == []
    assert match_section_refs(None, RETRIEVED, REF_MAP) == []
