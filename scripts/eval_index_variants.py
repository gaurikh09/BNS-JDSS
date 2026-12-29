"""
scripts/eval_index_variants.py
──────────────────────────────
Compare index layouts (section-level vs window-level) on three query sets and
several BM25 weights. Does not touch the live index.

  dev        26 queries, used to choose the BM25 weight
  held-out   34 queries, written before tuning
  long       16 queries about long sections, where the answer (usually the
             punishment clause) lies beyond the first 512 tokens

Usage
-----
    python scripts/eval_index_variants.py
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

import compare_retrieval_modes as base
import tune_hybrid_weight as tune

# (query, act, section_number). The expected section's heading was checked in the DB.
LONG_SET = [
    ("punishment for stealing a mobile phone", "BNS", "303"),
    ("jail term for taking someone's bicycle without permission", "BNS", "303"),
    ("imprisonment for stealing a wallet from a pocket", "BNS", "303"),
    ("how long is the sentence for embezzling company money entrusted to an employee", "BNS", "316"),
    ("penalty for lying to a person to get his money", "BNS", "318"),
    ("punishment for damaging a neighbour's car", "BNS", "324"),
    ("sentence for slander of a person's reputation", "BNS", "356"),
    ("imprisonment for publishing statements that harm someone's reputation", "BNS", "356"),
    ("punishment for an act of terrorism", "BNS", "113"),
    ("penalty for running an organised crime syndicate", "BNS", "111"),
    ("punishment for being a member of an unlawful assembly", "BNS", "189"),
    ("punishment for robbery", "BNS", "309"),
    ("punishment for extortion", "BNS", "308"),
    ("imprisonment for selling obscene books", "BNS", "294"),
    ("jail for causing hurt with a weapon", "BNS", "118"),
    ("punishment for wrongful confinement", "BNS", "127"),
]

INDEXES = {
    # Built with: build_legal_index --granularity section (same cleaned 1,059 sections)
    "section-level": PROJECT_ROOT / "data" / "faiss_index_sections_clean",
    "window-level": PROJECT_ROOT / "data" / "faiss_index",  # the live index
}
ALPHAS = [0.0, 0.1, 0.2, 0.3, 0.4]
SETS = {"dev": base.BENCHMARK, "held-out": tune.HELD_OUT, "long": LONG_SET}


def main():
    from ai.embeddings.encoder import get_encoder

    encoder = get_encoder()
    all_queries = [q for items in SETS.values() for q, _, _ in items]
    report = {}

    print(f"{'index':14s} {'alpha':>5s} | " + " | ".join(f"{n:>8s} MRR  R@1  R@5" for n in SETS))
    for name, path in INDEXES.items():
        if not path.exists():
            print(f"{name}: missing ({path})")
            continue
        searcher = base.Searcher(path, encoder)
        cache = {q: tune.score_maps(searcher, q) for q in all_queries}
        report[name] = {}
        for a in ALPHAS:
            row = {n: tune.evaluate(searcher, items, cache, a) for n, items in SETS.items()}
            report[name][str(a)] = row
            cells = " | ".join(
                f"{row[n]['MRR']:12.3f} {row[n]['R@1']:4.2f} {row[n]['R@5']:4.2f}" for n in SETS
            )
            print(f"{name:14s} {a:5.1f} | {cells}")

    out = PROJECT_ROOT / "data" / "validation" / "index_variants.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved: {out}")


if __name__ == "__main__":
    main()
