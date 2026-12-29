"""
scripts/english_regression.py
─────────────────────────────
English regression check through the production search function.

For every English query in compare_retrieval_modes.BENCHMARK and
tune_hybrid_weight.HELD_OUT, store the top-10 (act_code, section_number) list
from search_persistent_index(q, top_k=10, rerank=False). Run with --before
before the Hindi feature, and with --after once it is in place; --after fails
unless every list is identical.

Usage
-----
    python scripts/english_regression.py --before
    python scripts/english_regression.py --after
"""
import argparse
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django  # noqa: E402

django.setup()

import compare_retrieval_modes as base  # noqa: E402
import tune_hybrid_weight as tune  # noqa: E402

from apps.retrieval.services import search_persistent_index  # noqa: E402

OUT_DIR = PROJECT_ROOT / "data" / "validation"


def top10() -> dict:
    out = {}
    for q, _, _ in list(base.BENCHMARK) + list(tune.HELD_OUT):
        res = search_persistent_index(q, top_k=10, rerank=False)
        out[q] = [[r["act_code"], base.section_number(r)] for r in res]
    return out


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--before", action="store_true")
    g.add_argument("--after", action="store_true")
    args = ap.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cur = top10()
    name = "english_regression_before.json" if args.before else "english_regression_after.json"
    (OUT_DIR / name).write_text(json.dumps(cur, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(cur)} English queries recorded -> {name}")
    if args.after:
        before = json.loads((OUT_DIR / "english_regression_before.json").read_text(encoding="utf-8"))
        diff = [q for q in before if before[q] != cur.get(q)]
        print(f"Identical top-10 lists: {len(before) - len(diff)}/{len(before)}")
        for q in diff:
            print(f"  DIFF: {q}")
        sys.exit(0 if not diff else 1)


if __name__ == "__main__":
    main()
