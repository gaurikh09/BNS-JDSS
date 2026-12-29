"""
tests/test_json_utils.py
─────────────────────────
Lenient JSON parsing of LLM output.

Run:
    pytest tests/test_json_utils.py -v
"""

import json

from ai.llm.json_utils import parse_json_lenient


def test_valid_json():
    assert parse_json_lenient('{"a": 1}') == ({"a": 1}, False)


def test_code_fences_and_prose():
    assert parse_json_lenient('```json\n{"a": [1, 2]}\n```')[0] == {"a": [1, 2]}
    assert parse_json_lenient('Here you go: {"a": 1} hope this helps')[0] == {"a": 1}


def test_truncated_list_keeps_complete_items():
    full = {"claims": [{"claim_text": f"claim {i}", "confidence": 0.9} for i in range(5)],
            "summary": "s"}
    raw = json.dumps(full, indent=2)
    cut = raw[: raw.index('"claim 4"') + 3]            # stops inside the fifth claim
    data, truncated = parse_json_lenient(cut)
    assert truncated is True
    assert [c["claim_text"] for c in data["claims"]] == [f"claim {i}" for i in range(4)]


def test_truncated_inside_a_string():
    raw = '{"claims": [{"claim_text": "first"}, {"claim_text": "sec'
    data, truncated = parse_json_lenient(raw)
    assert truncated and data == {"claims": [{"claim_text": "first"}]}


def test_truncated_string_list():
    raw = '{"key_questions": ["one?", "two?", "thr'
    data, truncated = parse_json_lenient(raw)
    assert truncated and data == {"key_questions": ["one?", "two?"]}


def test_braces_inside_strings_are_ignored():
    raw = '{"a": "text with } and ] inside", "b": [1, 2'
    data, truncated = parse_json_lenient(raw)
    assert truncated and data["a"] == "text with } and ] inside"


def test_escaped_quotes():
    raw = r'{"a": "he said \"stop\"", "b": [{"x": 1}, {"x": '
    data, truncated = parse_json_lenient(raw)
    assert truncated and data == {"a": 'he said "stop"', "b": [{"x": 1}]}


def test_nothing_recoverable():
    assert parse_json_lenient("") == ({}, False)
    assert parse_json_lenient("no json here") == ({}, False)
    assert parse_json_lenient('{"a": ') == ({}, False)


def test_top_level_list_is_rejected():
    assert parse_json_lenient("[1, 2, 3]") == ({}, False)
