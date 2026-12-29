"""Devanagari BM25 tokeniser; the English tokeniser must not change."""
import pickle

from ai.retrieval.bm25_index import BM25Index, _tokenise, _tokenise_hi


def test_matras_and_conjuncts_kept():
    assert _tokenise_hi("हत्या की सज़ा") == ["हत्या", "सजा"]
    assert "प्रक्रिया" in _tokenise_hi("दंड प्रक्रिया संहिता")


def test_nukta_chandrabindu_and_nasal():
    assert _tokenise_hi("सज़ा") == _tokenise_hi("सजा")
    assert _tokenise_hi("पहुँचाना") == _tokenise_hi("पहुंचाना")
    assert _tokenise_hi("दण्ड") == _tokenise_hi("दंड")
    assert _tokenise_hi("सन्त") == _tokenise_hi("संत")
    assert _tokenise_hi("बन्ध") == _tokenise_hi("बंध")
    assert _tokenise_hi("सम्पत्ति") == _tokenise_hi("संपत्ति")
    assert _tokenise_hi("अङ्क") == _tokenise_hi("अंक")
    assert _tokenise_hi("पञ्च") == _tokenise_hi("पंच")


def test_danda_digits_zw_and_stopwords():
    assert _tokenise_hi("धारा १०३ में।") == ["धारा", "103"]
    assert _tokenise_hi("द्\u200dवारा") == []          # ZWJ dropped, then a stopword
    assert _tokenise_hi("BNS धारा 103") == ["bns", "धारा", "103"]


def test_english_tokeniser_unchanged():
    assert _tokenise("Punishment for theft of movable property, Section 303(2).") == [
        "punishment", "theft", "movable", "property", "section", "303", "2"]
    assert _tokenise("हत्या की सजा") == []


def test_hindi_index_ranks_matching_passage():
    idx = BM25Index(tokeniser="hi")
    idx.build([{"id": "a", "text": "धारा 103: हत्या के लिए दंड"},
               {"id": "b", "text": "धारा 303: चोरी के लिए दंड"},
               {"id": "c", "text": "धारा 64: बलात्कार के लिए दंड"}])
    assert idx.query("हत्या की सज़ा")[0][0]["id"] == "a"
    raw = idx.query("हत्या", normalise=False)
    assert raw[0][1] > 1.0 or raw[0][1] > 0


def test_save_load_keeps_tokeniser(tmp_path):
    idx = BM25Index(tokeniser="hi")
    idx.build([{"id": "a", "text": "हत्या"}, {"id": "b", "text": "चोरी"}])
    idx.save(str(tmp_path))
    assert BM25Index.load(str(tmp_path)).tokeniser == "hi"


def test_load_old_pickle_without_tokeniser_key(tmp_path):
    from rank_bm25 import BM25Okapi
    with open(tmp_path / "bm25_index.pkl", "wb") as f:
        pickle.dump({"bm25": BM25Okapi([["theft"], ["murder"]]),
                     "passages": [{"id": 1, "text": "theft"}, {"id": 2, "text": "murder"}]}, f)
    idx = BM25Index.load(str(tmp_path))
    assert idx.tokeniser == "en"
    assert idx.query("theft")[0][0]["id"] == 1
