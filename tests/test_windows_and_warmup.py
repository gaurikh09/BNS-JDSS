"""
tests/test_windows_and_warmup.py
─────────────────────────────────
Window splitting for long sections, and the rule for when the server warms up
its retrieval models. No models are loaded.

Run:
    pytest tests/test_windows_and_warmup.py -v
"""

import re
import sys
import types

import pytest

from ai.retrieval.hybrid_retriever import (
    WINDOW_CHARS,
    _sections_to_window_passages,
    _split_windows,
    aggregate_to_sections,
)


def _squash(s):
    return re.sub(r"\s+", " ", s).strip()


class TestSplitWindows:
    def test_short_text_is_one_window(self):
        assert _split_windows("hello world", 100) == ["hello world"]

    def test_every_window_fits(self):
        text = "\n".join(f"line number {i} " + "x" * 40 for i in range(200))
        windows = _split_windows(text, 500)
        assert len(windows) > 1
        assert all(len(w) <= 500 for w in windows)

    def test_no_text_is_lost_or_reordered(self):
        text = "\n".join(f"(clause {i}) whoever commits offence {i} shall be punished" for i in range(120))
        windows = _split_windows(text, 400)
        assert _squash(" ".join(windows)) == _squash(text)

    def test_single_overlong_line_is_cut(self):
        windows = _split_windows("a" * 1000, 300)
        assert [len(w) for w in windows] == [300, 300, 300, 100]
        assert "".join(windows) == "a" * 1000

    def test_empty_text(self):
        assert _split_windows("", 100) == [""]


def _section(num, heading, text, sid=1, punishment=""):
    act = types.SimpleNamespace(code="BNS")
    return types.SimpleNamespace(
        id=sid, section_number=num, heading=heading, statutory_text=text,
        punishment=punishment, act=act, full_reference=f"Section {num}, BNS",
        source_url="", verification_status="EXTRACTED",
        retrieval_text=lambda: f"Section {num}: {heading}\n{text}",
    )


class TestWindowPassages:
    def test_late_text_is_indexed(self):
        # The punishment clause sits far beyond any 512-token limit.
        body = ("illustration filler words " * 400) + "\n(2) Whoever commits theft shall be punished."
        passages = _sections_to_window_passages([_section("303", "Theft", body)])
        assert len(passages) > 1
        assert "shall be punished" in passages[-1]["text"]

    def test_every_window_carries_header_and_section_id(self):
        passages = _sections_to_window_passages(
            [_section("303", "Theft", "word " * 2000, sid=7)]
        )
        assert all(p["text"].startswith("Section 303: Theft\n") for p in passages)
        assert {p["section_id"] for p in passages} == {7}
        assert all(len(p["text"]) <= WINDOW_CHARS for p in passages)
        assert len({p["id"] for p in passages}) == len(passages)

    def test_short_section_is_one_window(self):
        assert len(_sections_to_window_passages([_section("10", "Short", "Brief text.")])) == 1


class TestAggregation:
    def test_best_window_decides_the_section_score(self):
        passages = _sections_to_window_passages(
            [_section("303", "Theft", "word " * 2000, sid=1),
             _section("304", "Snatching", "other text", sid=2)]
        )
        by_id = {p["id"]: p for p in passages}
        weak, strong = passages[0]["id"], passages[2]["id"]
        results = aggregate_to_sections({}, {weak: 0.1, strong: 0.9, passages[-1]["id"]: 0.3}, by_id)
        theft = next(r for r in results if r["object_id"] == 1)
        assert theft["vector_score"] == pytest.approx(0.9)
        assert len([r for r in results if r["object_id"] == 1]) == 1


class TestMatchedText:
    def test_best_window_text_is_kept_for_the_reranker(self):
        passages = _sections_to_window_passages([_section("303", "Theft", "word " * 2000, sid=1)])
        by_id = {p["id"]: p for p in passages}
        best = passages[2]
        results = aggregate_to_sections({}, {best["id"]: 0.9, passages[0]["id"]: 0.1}, by_id)
        assert len(results) == 1
        assert results[0]["matched_text"] == best["text"]
        # The displayed snippet still starts at the beginning of the section
        assert results[0]["snippet"].startswith("Section 303: Theft")


class TestWarmUpRule:
    @pytest.fixture
    def rule(self, settings, monkeypatch):
        from apps.retrieval.apps import _should_warm_up

        settings.RETRIEVAL_WARMUP = True
        monkeypatch.delenv("RUN_MAIN", raising=False)

        def check(argv, run_main=None):
            monkeypatch.setattr(sys, "argv", argv)
            if run_main:
                monkeypatch.setenv("RUN_MAIN", run_main)
            return _should_warm_up()

        return check

    def test_off_by_setting(self, settings, monkeypatch):
        from apps.retrieval.apps import _should_warm_up

        settings.RETRIEVAL_WARMUP = False
        monkeypatch.setattr(sys, "argv", ["manage.py", "runserver", "--noreload"])
        assert _should_warm_up() is False

    def test_runserver_reloader_parent_does_not_warm_up(self, rule):
        assert rule(["manage.py", "runserver"]) is False

    def test_runserver_reloaded_child_warms_up(self, rule):
        assert rule(["manage.py", "runserver"], run_main="true") is True

    def test_runserver_noreload_warms_up(self, rule):
        assert rule(["manage.py", "runserver", "--noreload"]) is True

    @pytest.mark.parametrize("argv", [
        ["manage.py", "test"], ["manage.py", "migrate"], ["manage.py", "shell"],
        ["manage.py", "build_legal_index"], ["pytest"],
    ])
    def test_other_commands_never_warm_up(self, rule, argv):
        assert rule(argv) is False

    def test_wsgi_server_warms_up(self, rule):
        assert rule(["/venv/bin/gunicorn", "config.wsgi"]) is True
