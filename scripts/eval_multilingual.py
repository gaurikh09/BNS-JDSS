"""
scripts/eval_multilingual.py
────────────────────────────
Measure how well Hindi queries retrieve the right section, with and without
the Hindi-to-English query expansion in ai/retrieval/query_expansion.py.

Two query sets, each with one expected section checked against its heading:
  hinglish     24 romanised-Hindi queries
  devanagari   12 Devanagari queries

The glossary was written before these queries, from general legal vocabulary.
Some queries use words that are not in the glossary, so they also test
queries the glossary only partly covers. Retrieval is first-stage hybrid
(BM25 weight 0.1) on the live index, without the re-ranker.

Usage
-----
    python scripts/eval_multilingual.py [--out PATH]

An additive third set, devanagari-hi (25 natural Devanagari questions, each
checked against the English heading), was written before the official Hindi
section text was imported, so it does not copy Hindi titles. For the
Devanagari sets a "pipeline-noglossary" row runs the production function with
the glossary expansion switched off (measurement only, via mock.patch).
"""
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django
django.setup()

from django.conf import settings

import compare_retrieval_modes as base
import tune_hybrid_weight as tune
from ai.retrieval.query_expansion import expand_query

HINGLISH = [
    ("mobile phone chori karne ki saza", "BNS", "303"),
    ("chain chheen kar bhagne wale ko kya saza milti hai", "BNS", "304"),
    ("dukaan se paise lootna", "BNS", "309"),
    ("kisi ko jaan se maarne ki dhamki dena", "BNS", "351"),
    ("dahej ki wajah se shaadi ke baad bahu ki maut", "BNS", "80"),
    ("naukar ne maalik ka paisa hadap liya", "BNS", "316"),
    ("dhokhe se kisi se paise lena", "BNS", "318"),
    ("jaali dastavez banana", "BNS", "336"),
    ("bachche ka apharan", "BNS", "137"),
    ("mahila ka peecha karna", "BNS", "78"),
    ("kisi ki manhani karna", "BNS", "356"),
    ("jhooti gawahi dena", "BNS", "229"),
    ("dange mein hinsa karna", "BNS", "191"),
    ("pati ya sasural dwara patni par krurata", "BNS", "85"),
    ("dusri shaadi karna jab pehli patni zinda ho", "BNS", "82"),
    ("hatya ki saza", "BNS", "103"),
    ("balatkar ki saza", "BNS", "64"),
    ("FIR kaise darj hoti hai", "BNSS", "173"),
    ("gair-jamanti apradh mein jamanat", "BNSS", "480"),
    ("pulis bina warrant ke giraftari", "BNSS", "35"),
    ("police ke saamne diya gaya iqbal-e-jurm", "BSA", "23"),
    ("sabut ka bojh kis par hota hai", "BSA", "104"),
    ("electronic record ko saboot ke roop mein manna", "BSA", "63"),
    ("kisi ke ghar mein raat ko chupke se ghusna", "BNS", "331"),
]

DEVANAGARI = [
    ("चोरी की सज़ा", "BNS", "303"),
    ("बलात्कार की सज़ा", "BNS", "64"),
    ("हत्या की सज़ा", "BNS", "103"),
    ("दहेज हत्या", "BNS", "80"),
    ("धोखाधड़ी", "BNS", "318"),
    ("डकैती", "BNS", "310"),
    ("मानहानि", "BNS", "356"),
    ("अपहरण", "BNS", "137"),
    ("जालसाजी", "BNS", "336"),
    ("अग्रिम जमानत", "BNSS", "482"),
    ("झूठी गवाही", "BNS", "229"),
    ("आतंकवादी कृत्य", "BNS", "113"),
]


# Written before the Hindi section text was imported; expected sections
# checked against the English heading only.
DEVANAGARI_HI = [
    ("हत्या किसे कहते हैं", "BNS", "101"),
    ("गैर इरादतन हत्या की सज़ा", "BNS", "105"),
    ("जानबूझकर चोट पहुँचाना", "BNS", "115"),
    ("गंभीर चोट पहुँचाने का अपराध", "BNS", "117"),
    ("महिला की लज्जा भंग करने के इरादे से हमला", "BNS", "74"),
    ("यौन उत्पीड़न", "BNS", "75"),
    ("सामूहिक बलात्कार", "BNS", "70"),
    ("धमकी देकर पैसे वसूलना", "BNS", "308"),
    ("आपराधिक षड्यंत्र", "BNS", "61"),
    ("हत्या की कोशिश", "BNS", "109"),
    ("देश की संप्रभुता और एकता को खतरे में डालना", "BNS", "152"),
    ("धर्म के आधार पर समूहों में दुश्मनी फैलाना", "BNS", "196"),
    ("सबूत मिटाना या अपराधी को बचाने के लिए झूठी जानकारी देना", "BNS", "238"),
    ("सार्वजनिक कुएँ या जलाशय का पानी गंदा करना", "BNS", "279"),
    ("पुलिस बिना वारंट कब गिरफ्तार कर सकती है", "BNSS", "35"),
    ("गिरफ्तार व्यक्ति को गिरफ्तारी के कारण बताना", "BNSS", "47"),
    ("चौबीस घंटे से ज्यादा हिरासत में नहीं रखना", "BNSS", "58"),
    ("संज्ञेय अपराध की सूचना पुलिस को देना", "BNSS", "173"),
    ("मजिस्ट्रेट के सामने इकबालिया बयान दर्ज करना", "BNSS", "183"),
    ("विचाराधीन कैदी को अधिकतम कितने समय तक जेल में रखा जा सकता है", "BNSS", "479"),
    ("स्वीकृति की परिभाषा", "BSA", "15"),
    ("दबाव या लालच देकर कराया गया कबूलनामा", "BSA", "22"),
    ("इलेक्ट्रॉनिक या डिजिटल रिकॉर्ड", "BSA", "61"),
    ("दहेज मृत्यु के बारे में उपधारणा", "BSA", "118"),
    ("गवाही कौन दे सकता है", "BSA", "124"),
]


def run_pipeline_no_glossary(items):
    """Production function with the glossary expansion switched off (measurement only)."""
    from unittest import mock
    with mock.patch("ai.retrieval.query_expansion.expand_query", lambda q: q):
        return run_pipeline(items)


def run(searcher, items, cache, expand):
    rows = [(expand_query(q) if expand else q, a, n) for q, a, n in items]
    for q, _, _ in rows:
        if q not in cache:
            cache[q] = tune.score_maps(searcher, q)
    return tune.evaluate(searcher, rows, cache, 0.1)


def _metrics(ranks):
    n = len(ranks)
    return {"MRR": sum(1.0 / r if r else 0.0 for r in ranks) / n,
            "R@1": sum(1 for r in ranks if r and r <= 1) / n,
            "R@5": sum(1 for r in ranks if r and r <= 5) / n}


def _rank(results, act, num):
    return next((i + 1 for i, r in enumerate(results)
                 if r["act_code"] == act and base.section_number(r) == num), None)


def run_reranked(sets):
    """
    Production first stage, then the production re-ranking step, run in two
    passes so the embedding model is freed before the re-ranker is loaded
    (on a machine with little free memory both do not fit at once).
    """
    import gc
    from apps.retrieval.services import _maybe_rerank, search_persistent_index
    from ai.embeddings.encoder import reset_encoder_cache
    from ai.retrieval.faiss_retriever import reset_faiss_cache
    from ai.retrieval.reranker import get_reranker

    first = {name: [(q, a, n, search_persistent_index(q, top_k=200, rerank=False))
                    for q, a, n in items] for name, items in sets.items()}
    reset_encoder_cache()
    reset_faiss_cache()
    gc.collect()
    scorer = get_reranker()
    scorer.score("warm up", ["load the model now"])  # fail loudly here, not per query
    out = {}
    for name, rows in first.items():
        ranks = []
        for q, a, n, results in rows:
            # The production code re-ranks with the expanded query
            reranked = _maybe_rerank(expand_query(q), results, top_k=10)
            ranks.append(_rank(reranked, a, n))
        out[name] = _metrics(ranks)
    return out


def run_pipeline(items):
    """Score the production function (expansion rule included, no re-ranker)."""
    from apps.retrieval.services import search_persistent_index

    rr, hits = [], {1: 0, 5: 0}
    for q, act, num in items:
        results = search_persistent_index(q, top_k=200, rerank=False)
        rank = next((i + 1 for i, r in enumerate(results)
                     if r["act_code"] == act and base.section_number(r) == num), None)
        rr.append(1.0 / rank if rank else 0.0)
        for k in hits:
            hits[k] += bool(rank and rank <= k)
    n = len(items)
    return {"MRR": sum(rr) / n, "R@1": hits[1] / n, "R@5": hits[5] / n}


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(PROJECT_ROOT / "data" / "validation" / "multilingual_eval.json"))
    args = ap.parse_args()
    from ai.embeddings.encoder import get_encoder

    searcher = base.Searcher(Path(settings.FAISS_INDEX_PATH), get_encoder())
    cache, report = {}, {}
    print(f"{'set':11s} {'n':>3s} | {'query':16s} {'MRR':>6s} {'R@1':>6s} {'R@5':>6s}")
    for name, items in (("hinglish", HINGLISH), ("devanagari", DEVANAGARI),
                        ("devanagari-hi", DEVANAGARI_HI), ("english-dev", base.BENCHMARK)):
        variants = [("plain", run(searcher, items, cache, False))]
        if name != "english-dev":
            variants.append(("expanded", run(searcher, items, cache, True)))
        variants.append(("pipeline", run_pipeline(items)))
        if name.startswith("devanagari"):
            variants.append(("pipeline-noglossary", run_pipeline_no_glossary(items)))
        for label, m in variants:
            report[f"{name}/{label}"] = m
            print(f"{name:13s} {len(items):3d} | {label:19s} "
                  f"{m['MRR']:6.3f} {m['R@1']:6.3f} {m['R@5']:6.3f}")

    # Show what the expansion added, for review
    print("\nExpansion examples:")
    for q, _, _ in HINGLISH[:4] + DEVANAGARI[:3]:
        print(f"  {q}  ->  {expand_query(q)[len(q):].strip()}")

    from django.conf import settings as dj_settings
    if getattr(dj_settings, "RERANKER_MODEL", ""):
        print(f"\nWith the re-ranker ({dj_settings.RERANKER_MODEL}, "
              f"{dj_settings.RERANK_CANDIDATES} candidates, blend {dj_settings.RERANK_BLEND}):")
        sets = {"hinglish": HINGLISH, "devanagari": DEVANAGARI,
                "devanagari-hi": DEVANAGARI_HI, "english-dev": base.BENCHMARK}
        searcher.faiss = None  # drop this script's reference to the embedding model
        for name, m in run_reranked(sets).items():
            report[f"{name}/rerank-every-query"] = m
            print(f"{name:11s} {len(sets[name]):3d} | {'rerank-all':16s} "
                  f"{m['MRR']:6.3f} {m['R@1']:6.3f} {m['R@5']:6.3f}")

    out = Path(args.out)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved: {out}")


if __name__ == "__main__":
    main()
