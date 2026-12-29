"""
scripts/tune_hybrid_weight.py
─────────────────────────────
Choose the BM25 weight (alpha) for hybrid fusion without overfitting.

  combined = alpha * bm25_norm + (1 - alpha) * dense_norm

Alpha is chosen on the DEV set (the benchmark in compare_retrieval_modes.py).
The chosen value is then scored once on a separate HELD-OUT set that was
written before any tuning. Expected sections were checked against section
headings in the database.

Usage
-----
    python scripts/tune_hybrid_weight.py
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
from ai.retrieval import hybrid_retriever as hr

# (query, act, section_number)
HELD_OUT = [
    ("causing death by rash or negligent driving", "BNS", "106"),
    ("encouraging a person to commit suicide", "BNS", "108"),
    ("man outraging the modesty of a woman by assault", "BNS", "74"),
    ("secretly watching or photographing a woman in a private act", "BNS", "77"),
    ("throwing acid on a person", "BNS", "124"),
    ("wife harassed and treated cruelly by husband's family", "BNS", "85"),
    ("agreement between persons to commit an illegal act", "BNS", "61"),
    ("group of five or more people gathering with a common illegal object", "BNS", "189"),
    ("violent clash by an unlawful assembly", "BNS", "191"),
    ("giving false testimony in court", "BNS", "229"),
    ("act that threatens the sovereignty and integrity of India", "BNS", "152"),
    ("organised crime syndicate kidnapping and extortion", "BNS", "111"),
    ("terrorist act to threaten the unity of the country", "BNS", "113"),
    ("armed gang committing robbery together", "BNS", "310"),
    ("stealing from a house where people live", "BNS", "305"),
    ("entering a house secretly at night to commit a crime", "BNS", "331"),
    ("selling adulterated milk", "BNS", "274"),
    ("dishonestly using someone else's property for oneself", "BNS", "314"),
    ("spreading hatred between religious communities", "BNS", "196"),
    ("attacking with a knife causing grievous injury", "BNS", "118"),
    ("causing a woman to miscarry", "BNS", "88"),
    ("buying and selling human beings for exploitation", "BNS", "143"),
    ("false promise of marriage to have sex", "BNS", "69"),
    ("rape of a woman by several persons", "BNS", "70"),
    ("marrying a second time while the first spouse is alive", "BNS", "82"),
    ("reckless act that endangers the lives of others", "BNS", "125"),
    ("police arresting a person without a warrant", "BNSS", "35"),
    ("how to register an FIR for a cognizable offence", "BNSS", "173"),
    ("bail for a non-bailable offence", "BNSS", "480"),
    ("anticipatory bail when apprehending arrest", "BNSS", "482"),
    ("confession made to a police officer is inadmissible", "BSA", "23"),
    ("admissibility of electronic records as evidence", "BSA", "63"),
    ("who bears the burden of proof", "BSA", "104"),
    ("statement of a dying person as evidence", "BSA", "26"),
]

ALPHAS = [round(a * 0.1, 1) for a in range(0, 11)]  # BM25 weight; dense = 1 - alpha


def score_maps(searcher, query):
    """Raw per-passage BM25 and (min-max normalised) dense scores for one query."""
    from ai.retrieval.hybrid_retriever import _minmax_normalise

    n = len(searcher.passage_by_id)
    vec = {p["id"]: s for p, s in searcher.faiss.query(query, top_k=n)}
    bm = {p["id"]: s for p, s in searcher.bm25.query(query, top_k=n)}
    return bm, _minmax_normalise(vec)


def evaluate(searcher, items, cache, alpha):
    from ai.retrieval.hybrid_retriever import aggregate_to_sections

    hr.BM25_WEIGHT, hr.VECTOR_WEIGHT = alpha, 1.0 - alpha
    rr, hits = [], {1: 0, 3: 0, 5: 0}
    for query, act, num in items:
        bm, vec = cache[query]
        if alpha == 0.0:
            bm = {}
        if alpha == 1.0:
            vec = {}
        results = aggregate_to_sections(bm, vec, searcher.passage_by_id)
        results.sort(key=lambda r: r["combined_score"], reverse=True)
        rank = next(
            (i + 1 for i, r in enumerate(results)
             if r["act_code"] == act and base.section_number(r) == num),
            None,
        )
        rr.append(1.0 / rank if rank else 0.0)
        for k in hits:
            if rank and rank <= k:
                hits[k] += 1
    n = len(items)
    return {"MRR": sum(rr) / n, "R@1": hits[1] / n, "R@3": hits[3] / n, "R@5": hits[5] / n}


def main():
    from ai.embeddings.encoder import get_encoder

    searcher = base.Searcher(Path(settings.FAISS_INDEX_PATH), get_encoder())
    dev, held = base.BENCHMARK, HELD_OUT
    cache = {q: score_maps(searcher, q) for q, _, _ in dev + held}

    dev_res = {a: evaluate(searcher, dev, cache, a) for a in ALPHAS}
    held_res = {a: evaluate(searcher, held, cache, a) for a in ALPHAS}

    # Pick alpha on DEV only. Ties go to the lowest alpha (more weight on dense).
    best = max(ALPHAS, key=lambda a: (round(dev_res[a]["MRR"], 6), -a))

    print(f"DEV n={len(dev)} | HELD-OUT n={len(held)}   (alpha = BM25 weight)")
    print(f"{'alpha':>5s} | {'dev MRR':>8s} {'dev R@5':>8s} | {'held MRR':>9s} {'held R@1':>9s} {'held R@5':>9s}")
    for a in ALPHAS:
        mark = "  <- chosen on dev" if a == best else ("  <- current default" if a == 0.4 else "")
        d, h = dev_res[a], held_res[a]
        print(f"{a:5.1f} | {d['MRR']:8.3f} {d['R@5']:8.3f} | {h['MRR']:9.3f} {h['R@1']:9.3f} {h['R@5']:9.3f}{mark}")

    out = PROJECT_ROOT / "data" / "validation" / "hybrid_weight_tuning.json"
    out.write_text(json.dumps({
        "chosen_alpha_on_dev": best,
        "dev": {str(a): v for a, v in dev_res.items()},
        "held_out": {str(a): v for a, v in held_res.items()},
    }, indent=2), encoding="utf-8")
    print(f"\nChosen alpha (dev only): {best}\nSaved: {out}")


if __name__ == "__main__":
    main()
