"""
tests/test_reranker.py
───────────────────────
Unit tests for the cross-encoder re-ranking step. A fake scorer is used, so
no model is downloaded.

Run:
    pytest tests/test_reranker.py -v
"""

import pytest

from ai.retrieval.reranker import (
    CrossEncoderReranker,
    _sigmoid,
    get_reranker,
    rerank_results,
    reset_reranker_cache,
)


def _results(*scores):
    return [
        {"object_id": i, "heading": f"S{i}", "combined_score": s, "snippet": f"text {i}"}
        for i, s in enumerate(scores)
    ]


class FakeScorer:
    """Returns preset scores in candidate order."""

    def __init__(self, scores):
        self._scores = scores
        self.seen = None

    def score(self, query, passages):
        self.seen = (query, list(passages))
        return self._scores[: len(passages)]


class BrokenScorer:
    def score(self, query, passages):
        raise RuntimeError("model unavailable")


def _text(r):
    return r["snippet"]


class TestRerankResults:
    def test_reranker_alone_reorders(self):
        res = _results(0.9, 0.8, 0.7)
        out = rerank_results("q", res, _text, FakeScorer([0.1, 0.2, 0.95]), blend=1.0)
        assert [r["object_id"] for r in out] == [2, 1, 0]

    def test_blend_zero_keeps_first_stage_order(self):
        res = _results(0.9, 0.8, 0.7)
        out = rerank_results("q", res, _text, FakeScorer([0.1, 0.2, 0.95]), blend=0.0)
        assert [r["object_id"] for r in out] == [0, 1, 2]

    def test_blend_mixes_both_scores(self):
        res = _results(0.8, 0.6)
        out = rerank_results("q", res, _text, FakeScorer([0.2, 1.0]), blend=0.5)
        by_id = {r["object_id"]: r for r in out}
        assert by_id[0]["combined_score"] == pytest.approx(0.5)   # 0.5*0.2 + 0.5*0.8
        assert by_id[1]["combined_score"] == pytest.approx(0.8)   # 0.5*1.0 + 0.5*0.6

    def test_keeps_both_scores_for_audit(self):
        out = rerank_results("q", _results(0.9), _text, FakeScorer([0.3]), blend=1.0)
        assert out[0]["first_stage_score"] == 0.9
        assert out[0]["rerank_score"] == 0.3

    def test_only_top_candidates_are_scored_and_tail_stays_below(self):
        res = _results(0.9, 0.8, 0.7, 0.6)
        scorer = FakeScorer([0.1, 0.2])
        out = rerank_results("q", res, _text, scorer, candidates=2, blend=1.0)
        assert len(scorer.seen[1]) == 2
        assert [r["object_id"] for r in out] == [1, 0, 2, 3]

    def test_input_is_not_mutated(self):
        res = _results(0.9, 0.8)
        rerank_results("q", res, _text, FakeScorer([0.1, 0.9]), blend=1.0)
        assert res[0]["combined_score"] == 0.9
        assert "rerank_score" not in res[0]

    def test_scorer_failure_returns_original_order(self):
        res = _results(0.9, 0.8)
        out = rerank_results("q", res, _text, BrokenScorer())
        assert out == res

    def test_empty_results(self):
        assert rerank_results("q", [], _text, FakeScorer([])) == []

    def test_blend_is_clamped(self):
        out = rerank_results("q", _results(0.5), _text, FakeScorer([0.9]), blend=7.0)
        assert out[0]["combined_score"] == pytest.approx(0.9)


class _FakeModel:
    """Stands in for sentence_transformers.CrossEncoder; counts scored pairs."""

    def __init__(self):
        self.scored = []

    def predict(self, pairs, batch_size=8, show_progress_bar=False, activation_fn=None):
        self.scored.extend(pairs)
        return [0.0 for _ in pairs]  # logit 0 -> score 0.5


class TestScoreCache:
    def _reranker(self):
        r = CrossEncoderReranker("x")
        r._model = _FakeModel()
        return r

    def test_repeated_pairs_are_scored_once(self):
        r = self._reranker()
        assert r.score("q", ["a", "b"]) == [0.5, 0.5]
        r.score("q", ["a", "b"])
        assert len(r._model.scored) == 2

    def test_only_new_pairs_reach_the_model(self):
        r = self._reranker()
        r.score("q", ["a", "b"])
        r.score("q", ["b", "c"])
        assert r._model.scored == [("q", "a"), ("q", "b"), ("q", "c")]

    def test_same_passage_under_another_query_is_scored_again(self):
        r = self._reranker()
        r.score("q1", ["a"])
        r.score("q2", ["a"])
        assert len(r._model.scored) == 2

    def test_duplicate_passages_in_one_call(self):
        r = self._reranker()
        assert r.score("q", ["a", "a"]) == [0.5, 0.5]
        assert len(r._model.scored) == 1

    def test_cache_is_bounded(self):
        r = self._reranker()
        r._cache_size = 3
        r.score("q", ["a", "b", "c", "d", "e"])
        assert len(r._cache) == 3


class TestLoadFailureCooldown:
    def test_failed_load_is_not_retried_at_once(self, monkeypatch):
        r = CrossEncoderReranker("x")
        calls = []

        def boom():
            calls.append(1)
            raise OSError("paging file too small")

        monkeypatch.setattr(r, "_load_model", boom)
        with pytest.raises(OSError):
            r.score("q", ["a"])
        with pytest.raises(RuntimeError, match="unavailable"):
            r.score("q", ["b"])
        assert len(calls) == 1

    def test_retry_after_cooldown(self, monkeypatch):
        import ai.retrieval.reranker as mod

        r = CrossEncoderReranker("x")
        monkeypatch.setattr(mod, "LOAD_RETRY_SECONDS", 0)
        monkeypatch.setattr(r, "_load_model", lambda: (_ for _ in ()).throw(OSError("x")))
        with pytest.raises(OSError):
            r.score("q", ["a"])

        def ok():
            r._model = _FakeModel()

        monkeypatch.setattr(r, "_load_model", ok)
        assert r.score("q", ["a"]) == [0.5]
        assert r._load_failed_at is None

    def test_pipeline_falls_back_to_first_stage(self, monkeypatch):
        r = CrossEncoderReranker("x")
        monkeypatch.setattr(r, "_load_model", lambda: (_ for _ in ()).throw(OSError("x")))
        res = _results(0.9, 0.8)
        assert rerank_results("q", res, _text, r) == res
        assert rerank_results("q", res, _text, r) == res   # cooldown path, no reload


class TestFactory:
    def test_disabled_by_default(self, settings):
        settings.RERANKER_MODEL = ""
        reset_reranker_cache()
        assert get_reranker() is None

    def test_enabled_when_model_set(self, settings):
        settings.RERANKER_MODEL = "some/model"
        reset_reranker_cache()
        r = get_reranker()
        assert isinstance(r, CrossEncoderReranker)
        assert r.model_name == "some/model"
        # Creating the wrapper must not load or download the model
        assert r._model is None
        reset_reranker_cache()


class TestSigmoid:
    def test_midpoint_and_range(self):
        assert _sigmoid(0.0) == pytest.approx(0.5)
        assert 0.0 < _sigmoid(-10) < 0.001
        assert 0.999 < _sigmoid(10) < 1.0

    def test_no_overflow_at_extremes(self):
        assert _sigmoid(-1000) == pytest.approx(0.0)
        assert _sigmoid(1000) == pytest.approx(1.0)
