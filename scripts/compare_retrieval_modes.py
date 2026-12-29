"""
scripts/compare_retrieval_modes.py
──────────────────────────────────
Quick retrieval benchmark: BM25-only vs dense-only vs hybrid, over a
section-level index and a chunk-level index.

The queries and expected sections below were written by the project team
and checked against section headings in the database. This is a small
smoke benchmark (not a reviewed RetrievalBenchmarkItem set), so treat the
numbers as indicative.

Usage
-----
    python scripts/compare_retrieval_modes.py
    python scripts/compare_retrieval_modes.py --build-section-index   # one-off, ~10 min on CPU
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django
django.setup()

from django.conf import settings

# (query, act, section_number)
BENCHMARK = [
    ("punishment for stealing a mobile phone", "BNS", "303"),
    ("snatching a chain from a woman on the road", "BNS", "304"),
    ("taking money by threatening to harm someone", "BNS", "308"),
    ("robbing a person at knifepoint", "BNS", "309"),
    ("employee misused funds entrusted to him", "BNS", "316"),
    ("buying property knowing it was stolen", "BNS", "317"),
    ("cheating a person to deliver property dishonestly", "BNS", "318"),
    ("damaging someone's property deliberately", "BNS", "324"),
    ("entering someone's house to commit an offence", "BNS", "329"),
    ("forging a document", "BNS", "336"),
    ("threatening someone with death", "BNS", "351"),
    ("defaming a person by publishing false statements", "BNS", "356"),
    ("unlawfully stopping a person from moving", "BNS", "126"),
    ("kidnapping a child", "BNS", "137"),
    ("following a woman repeatedly and contacting her online", "BNS", "78"),
    ("unwelcome sexual remarks at the workplace", "BNS", "75"),
    ("punishment for rape", "BNS", "64"),
    ("bride died within seven years of marriage due to dowry harassment", "BNS", "80"),
    ("punishment for murder", "BNS", "103"),
    ("attempting to kill someone", "BNS", "109"),
    ("causing a bone fracture to someone", "BNS", "116"),
    ("slapping or causing minor hurt to a person", "BNS", "115"),
    ("Section 303 BNS theft", "BNS", "303"),
    ("BNS 318 cheating", "BNS", "318"),
    ("audio video recording of search and seizure", "BNSS", "105"),
    ("presumption as to dowry death in evidence law", "BSA", "118"),
]

SECTION_INDEX_DIR = PROJECT_ROOT / "data" / "faiss_index_sections"


def build_section_index(encoder):
    from ai.embeddings.indexer import build_index
    from ai.retrieval.bm25_index import BM25Index
    from ai.retrieval.hybrid_retriever import _sections_to_passages
    from apps.legal_sources.models import Section

    passages = _sections_to_passages(Section.objects.select_related("act"))
    SECTION_INDEX_DIR.mkdir(parents=True, exist_ok=True)
    build_index(passages, encoder, str(SECTION_INDEX_DIR), batch_size=64)
    bm25 = BM25Index()
    bm25.build(passages)
    bm25.save(str(SECTION_INDEX_DIR))


class Searcher:
    def __init__(self, index_dir, encoder):
        from ai.embeddings.indexer import load_index
        from ai.retrieval.bm25_index import BM25Index
        from ai.retrieval.faiss_retriever import FAISSRetriever

        index, meta = load_index(str(index_dir))
        self.faiss = FAISSRetriever(index, meta, encoder)
        self.bm25 = BM25Index.load(str(index_dir))
        self.passage_by_id = {p["id"]: p for p in meta}

    def search(self, query, mode):
        from ai.retrieval.hybrid_retriever import _minmax_normalise, aggregate_to_sections

        vec, bm = {}, {}
        if mode in ("dense", "hybrid"):
            for p, s in self.faiss.query(query, top_k=len(self.passage_by_id)):
                vec[p["id"]] = s
            vec = _minmax_normalise(vec)
        if mode in ("bm25", "hybrid"):
            for p, s in self.bm25.query(query, top_k=len(self.passage_by_id)):
                bm[p["id"]] = s
        results = aggregate_to_sections(bm, vec, self.passage_by_id)
        results.sort(key=lambda r: r["combined_score"], reverse=True)
        return results


def section_number(result):
    m = re.match(r"\s*Section\s+([0-9A-Za-z()]+)", result.get("reference", ""))
    return m.group(1).rstrip(",") if m else ""


def evaluate(searcher, mode):
    rr, hits = [], {1: 0, 3: 0, 5: 0}
    for query, act, num in BENCHMARK:
        results = searcher.search(query, mode)
        rank = next(
            (i + 1 for i, r in enumerate(results)
             if r["act_code"] == act and section_number(r) == num),
            None,
        )
        rr.append(1.0 / rank if rank else 0.0)
        for k in hits:
            if rank and rank <= k:
                hits[k] += 1
    n = len(BENCHMARK)
    return {
        "MRR": round(sum(rr) / n, 3),
        "R@1": round(hits[1] / n, 3),
        "R@3": round(hits[3] / n, 3),
        "R@5": round(hits[5] / n, 3),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-section-index", action="store_true")
    args = ap.parse_args()

    from ai.embeddings.encoder import get_encoder
    encoder = get_encoder()

    if args.build_section_index or not SECTION_INDEX_DIR.exists():
        if not args.build_section_index:
            print("Section-level index not found; run with --build-section-index to compare.")
        else:
            print("Building section-level index (one-off) ...")
            build_section_index(encoder)

    indexes = {"chunk-level": Path(settings.FAISS_INDEX_PATH)}
    if SECTION_INDEX_DIR.exists():
        indexes["section-level"] = SECTION_INDEX_DIR

    report = {}
    print(f"\nQueries: {len(BENCHMARK)}")
    print(f"{'index':14s} {'mode':8s} {'MRR':>6s} {'R@1':>6s} {'R@3':>6s} {'R@5':>6s}")
    for name, path in indexes.items():
        searcher = Searcher(path, encoder)
        for mode in ("bm25", "dense", "hybrid"):
            m = evaluate(searcher, mode)
            report[f"{name}/{mode}"] = m
            print(f"{name:14s} {mode:8s} {m['MRR']:6.3f} {m['R@1']:6.3f} {m['R@3']:6.3f} {m['R@5']:6.3f}")

    out = PROJECT_ROOT / "data" / "validation" / "retrieval_mode_comparison.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved: {out}")


if __name__ == "__main__":
    main()
