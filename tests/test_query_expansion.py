"""
tests/test_query_expansion.py
──────────────────────────────
Unit tests for Hindi / Hinglish query expansion. Pure Python, no models.

Run:
    pytest tests/test_query_expansion.py -v
"""

import pytest

from ai.retrieval.query_expansion import expand_query, expansion_terms


class TestExpansion:
    def test_hinglish_theft_and_punishment(self):
        out = expand_query("mobile phone chori karne ki saza")
        assert out.startswith("mobile phone chori karne ki saza")
        assert "theft" in out and "punishment" in out

    def test_original_query_is_kept_and_terms_appended(self):
        q = "dahej ke liye maarpeet"
        out = expand_query(q)
        assert out.startswith(q + " ")
        assert "dowry" in out and "hurt" in out

    def test_devanagari(self):
        out = expand_query("चोरी की सज़ा")
        assert "theft" in out and "punishment" in out

    def test_devanagari_with_nukta_variants(self):
        assert "bail" in expand_query("अग्रिम ज़मानत") or "anticipatory bail" in expand_query("अग्रिम जमानत")

    def test_phrase_entries(self):
        assert "bigamy" in expand_query("dusri shaadi karna jab pehli patni zinda ho")
        assert "anticipatory bail" in expand_query("agrim jamanat")

    def test_spelling_variants(self):
        for q in ("zamanat kaise milti hai", "jamanat kaise milti hai"):
            assert "bail" in expand_query(q)

    def test_stem_matches_inflected_words(self):
        assert "robbery" in expand_query("dukaan mein lootne wale")
        assert "kidnapping" in expand_query("bachche ka apharan")

    def test_no_repeated_terms(self):
        terms = expansion_terms("chori chori chor")
        assert len(terms) == len({t.lower() for t in terms})


class TestScriptDetection:
    def test_devanagari_detected(self):
        from ai.retrieval.query_expansion import has_devanagari

        assert has_devanagari("चोरी की सज़ा")
        assert has_devanagari("theft की सज़ा")          # mixed script counts
        assert not has_devanagari("chori ki saza")
        assert not has_devanagari("")


class TestAverageScoreMaps:
    def test_averages_over_the_union_with_missing_as_zero(self):
        from apps.retrieval.services import _average_score_maps

        a = ({"p1": 1.0, "p2": 0.4}, {"p1": 0.8})
        b = ({"p2": 0.6, "p3": 1.0}, {"p1": 0.2, "p3": 1.0})
        bm, vec = _average_score_maps(a, b)
        assert bm == pytest.approx({"p1": 0.5, "p2": 0.5, "p3": 0.5})
        assert vec == pytest.approx({"p1": 0.5, "p3": 0.5})


class TestEnglishIsUntouched:
    @pytest.mark.parametrize("q", [
        "punishment for stealing a mobile phone",
        "Section 303 BNS theft",
        "the chorus sang loudly",             # contains 'chor' but is not that word
        "anticipatory bail when apprehending arrest",
        "causing a fracture to someone while resisting",
        "",
    ])
    def test_unchanged(self, q):
        assert expand_query(q) == q
        assert expansion_terms(q) == []
