"""
scripts/measure_search_latency.py
─────────────────────────────────
Search latency, measured with time.perf_counter().

Default (warm): 5 warm-up queries, then 30 timed queries per type (English,
Devanagari, Hinglish), each timed around search_persistent_index(..., rerank=False)
and around the API view (POST /api/legal-sources/search/, the call the UI makes).
Reports mean and p95 in seconds.

--cold: time the first Devanagari query in a fresh process, after
warm_up_models() (which loads the English models and, if present, the Hindi
index). Run once without the Hindi index and once with it to see the extra
first-query cost.

Usage
-----
    python scripts/measure_search_latency.py [--out PATH]
    python scripts/measure_search_latency.py --cold
"""
import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django  # noqa: E402

django.setup()

import compare_retrieval_modes as base  # noqa: E402
import eval_multilingual as ml  # noqa: E402

from apps.retrieval.services import search_persistent_index, warm_up_models  # noqa: E402


def _p95(xs):
    xs = sorted(xs)
    return xs[max(0, int(round(0.95 * len(xs))) - 1)]


def _queries():
    english = [q for q, _, _ in base.BENCHMARK]
    deva = [q for q, _, _ in ml.DEVANAGARI + ml.DEVANAGARI_HI]
    hing = [q for q, _, _ in ml.HINGLISH]

    def take(xs):
        return [xs[i % len(xs)] for i in range(30)]

    return {"english": take(english), "devanagari": take(deva), "hinglish": take(hing)}


def warm(out_path: Path):
    from django.contrib.auth import get_user_model
    from rest_framework.test import APIClient

    user = get_user_model().objects.filter(is_active=True).first()
    client = APIClient()
    client.force_authenticate(user=user)
    client.defaults["SERVER_NAME"] = "127.0.0.1"
    qs = _queries()
    for q in qs["english"][:2] + qs["devanagari"][:2] + qs["hinglish"][:1]:
        search_persistent_index(q, top_k=10, rerank=False)
    report = {}
    for kind, items in qs.items():
        fn, api = [], []
        for q in items:
            t = time.perf_counter()
            search_persistent_index(q, top_k=10, rerank=False)
            fn.append(time.perf_counter() - t)
            t = time.perf_counter()
            r = client.post("/api/legal-sources/search/", {"query": q, "top_k": 10}, format="json")
            api.append(time.perf_counter() - t)
            assert r.status_code == 200, r.status_code
        report[kind] = {
            "n": len(items),
            "function_mean_s": round(statistics.mean(fn), 4),
            "function_p95_s": round(_p95(fn), 4),
            "api_mean_s": round(statistics.mean(api), 4),
            "api_p95_s": round(_p95(api), 4),
        }
        print(f"{kind:10s} n={len(items)} function mean {report[kind]['function_mean_s']:.3f}s "
              f"p95 {report[kind]['function_p95_s']:.3f}s | API mean {report[kind]['api_mean_s']:.3f}s "
              f"p95 {report[kind]['api_p95_s']:.3f}s")
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Saved: {out_path}")


def cold():
    t = time.perf_counter()
    warm_up_models()
    w = time.perf_counter() - t
    q = ml.DEVANAGARI[0][0]
    t = time.perf_counter()
    search_persistent_index(q, top_k=10, rerank=False)
    first = time.perf_counter() - t
    print(json.dumps({"warm_up_s": round(w, 3), "first_devanagari_query_s": round(first, 4)}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cold", action="store_true")
    ap.add_argument("--out", default=str(PROJECT_ROOT / "data" / "validation" / "search_latency.json"))
    args = ap.parse_args()
    if args.cold:
        cold()
    else:
        warm(Path(args.out))


if __name__ == "__main__":
    main()
