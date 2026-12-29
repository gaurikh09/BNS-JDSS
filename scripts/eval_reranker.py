"""
scripts/eval_reranker.py
────────────────────────
Measure whether a cross-encoder re-ranker improves hybrid retrieval, and how
many candidates it needs.

Candidates are the top results of first-stage hybrid search (BM25 weight 0.1)
on the live index. The re-ranker scores the top MAX candidates once per query.
Smaller candidate counts reuse those scores, so no extra model time is needed.
For each candidate count, blends of re-ranker and first-stage score are
compared. The blend is chosen on the DEV set; the held-out and long-section
sets are for checking.

Usage
-----
    python scripts/eval_reranker.py
    python scripts/eval_reranker.py --model BAAI/bge-reranker-v2-m3 --max-candidates 20
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django
django.setup()

from django.conf import settings

import compare_retrieval_modes as base
import eval_index_variants as variants
import tune_hybrid_weight as tune
from ai.retrieval import hybrid_retriever as hr

BLENDS = [0.0, 0.25, 0.5, 0.75, 1.0]
CANDIDATE_COUNTS = [5, 10, 20]


def first_stage(searcher, query, cache):
    bm, vec = cache[query]
    results = hr.aggregate_to_sections(bm, vec, searcher.passage_by_id)
    results.sort(key=lambda r: r["combined_score"], reverse=True)
    return results


def metrics(ranks):
    n = len(ranks)
    return {
        "MRR": sum(1.0 / r if r else 0.0 for r in ranks) / n,
        "R@1": sum(1 for r in ranks if r and r <= 1) / n,
        "R@5": sum(1 for r in ranks if r and r <= 5) / n,
    }


def rank_of(results, act, num):
    return next(
        (i + 1 for i, r in enumerate(results)
         if r["act_code"] == act and base.section_number(r) == num),
        None,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="BAAI/bge-reranker-v2-m3")
    ap.add_argument("--max-candidates", type=int, default=20)
    ap.add_argument("--quantize", action="store_true", help="int8 dynamic quantization (CPU)")
    args = ap.parse_args()

    from ai.embeddings.encoder import get_encoder
    from ai.retrieval.reranker import CrossEncoderReranker, rerank_results
    from apps.legal_sources.models import Section

    hr.BM25_WEIGHT, hr.VECTOR_WEIGHT = 0.1, 0.9

    searcher = base.Searcher(Path(settings.FAISS_INDEX_PATH), get_encoder())
    sets = {"dev": base.BENCHMARK, "held-out": tune.HELD_OUT, "long": variants.LONG_SET}
    queries = [q for items in sets.values() for q, _, _ in items]
    cache = {q: tune.score_maps(searcher, q) for q in queries}

    # First-stage scores are cached, so the embedding model is no longer
    # needed. Free it before loading the re-ranker; on a machine with little
    # free memory the two models do not fit together.
    import gc
    from ai.embeddings.encoder import reset_encoder_cache
    searcher.faiss = None
    reset_encoder_cache()
    gc.collect()
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except ImportError:
        pass

    scorer = CrossEncoderReranker(args.model, quantize=args.quantize)
    sections = Section.objects.in_bulk()

    def text_for(r):
        # Same rule as apps/retrieval/services.py: the best-matching window.
        if r.get("matched_text"):
            return r["matched_text"]
        s = sections.get(r["object_id"])
        return s.retrieval_text() if s else r.get("snippet", "")

    print(f"Scoring {len(queries)} queries x {args.max_candidates} candidates with {args.model} ...")
    t0 = time.time()
    scored = {}
    for q in queries:
        head = first_stage(searcher, q, cache)[: args.max_candidates]
        scored[q] = scorer.score(q, [text_for(r) for r in head])
    secs = time.time() - t0
    per_query = secs / len(queries)
    print(f"Re-ranking took {secs:.0f}s ({per_query:.1f}s per query at {args.max_candidates} candidates)")

    class Cached:
        """Replays the stored scores; a smaller candidate list takes a prefix."""

        def __init__(self, q):
            self.q = q

        def score(self, query, passages):
            return scored[self.q][: len(passages)]

    def run(items, k, blend):
        ranks = []
        for q, act, num in items:
            full = first_stage(searcher, q, cache)
            out = full if blend is None else rerank_results(
                q, full, text_for, Cached(q), candidates=k, blend=blend)
            ranks.append(rank_of(out, act, num))
        return metrics(ranks)

    def cand_recall(items, k):
        return sum(1 for q, a, n in items if rank_of(first_stage(searcher, q, cache)[:k], a, n)) / len(items)

    report = {"model": args.model, "quantized": args.quantize,
              "seconds_per_query_at_max": round(per_query, 2),
              "first_stage": {n: run(items, 1, None) for n, items in sets.items()},
              "candidate_recall": {}, "results": {}, "chosen_blend_on_dev": {}}

    print("\nFirst stage only:  " + " | ".join(
        f"{n} {report['first_stage'][n]['MRR']:.3f}" for n in sets))
    for k in CANDIDATE_COUNTS:
        if k > args.max_candidates:
            continue
        report["candidate_recall"][k] = {n: cand_recall(items, k) for n, items in sets.items()}
        res = {b: {n: run(items, k, b) for n, items in sets.items()} for b in BLENDS}
        report["results"][k] = {str(b): v for b, v in res.items()}
        best = max(BLENDS, key=lambda b: round(res[b]["dev"]["MRR"], 6))
        report["chosen_blend_on_dev"][k] = best
        cr = report["candidate_recall"][k]
        print(f"\ncandidates={k}  (~{per_query * k / args.max_candidates:.1f}s/query)  "
              f"recall@{k}: " + " | ".join(f"{n} {cr[n]:.2f}" for n in sets))
        print(f"  {'blend':>5s} | " + " | ".join(f"{n:>8s} MRR  R@1" for n in sets))
        for b in BLENDS:
            mark = "  <- chosen on dev" if b == best else ""
            print(f"  {b:5.2f} | " + " | ".join(
                f"{res[b][n]['MRR']:12.3f} {res[b][n]['R@1']:4.2f}" for n in sets) + mark)

    slug = args.model.split("/")[-1] + ("-int8" if args.quantize else "")
    out = PROJECT_ROOT / "data" / "validation" / f"reranker_eval_{slug}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved: {out}")


if __name__ == "__main__":
    main()
