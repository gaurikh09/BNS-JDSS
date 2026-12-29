# -*- coding: utf-8 -*-
"""
End-to-end check of Hindi case input with the real local LLM (Ollama).

For each synthetic Hindi complaint (scripts/hindi_eval_cases.py): language
detection, the injection scan, claim extraction through the same function the
app uses (apps.submissions.services._llm_extract_claims_hi), span verification,
then retrieval exactly as the analysis pipeline does it (Hindi path + English
path, merged). Nothing is written to the database.

Fidelity of the claims is judged by a person: scripts/hindi_eval_judgements.json
holds the judgement per case; the script copies it into the output.

Usage: python scripts/eval_hindi_case_input.py [--out data/validation/hindi_case_input_eval.json]
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from hindi_eval_cases import CASES  # noqa: E402


def sec_key(r):
    m = re.search(r"(\d+[A-Z]?)", str(r.get("reference", "")))
    return (r.get("act_code", ""), m.group(1) if m else "")


def brief(results, n=5):
    return [{"rank": i, "act": sec_key(r)[0], "section": sec_key(r)[1],
             "heading": r.get("heading", ""), "score": round(float(r.get("combined_score", 0) or 0), 3),
             "matched_by": r.get("matched_by")}
            for i, r in enumerate(results[:n], 1)]


def first_hit(results, expected):
    exp = set(expected)
    for i, r in enumerate(results, 1):
        if sec_key(r) in exp:
            return i
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "data" / "validation" / "hindi_case_input_eval.json"))
    args = ap.parse_args()

    from ai.extraction.injection_detector import detect_injection
    from ai.extraction.language import detect_language
    from apps.analysis.services import build_english_retrieval_query, build_retrieval_query
    from apps.retrieval.services import search_bilingual, search_persistent_index
    from apps.submissions.services import _llm_extract_claims_hi

    judgements = {}
    jp = ROOT / "scripts" / "hindi_eval_judgements.json"
    if jp.exists():
        judgements = json.loads(jp.read_text(encoding="utf-8"))

    rows = []
    for case in CASES:
        text = case["text"]
        sub = SimpleNamespace(
            id=f"eval-{case['id']}", party=case["party"],
            case=SimpleNamespace(title=f"Synthetic {case['id']}", stage="INVESTIGATION", incident_summary="",
                                 get_stage_display=lambda: "Investigation"))
        row = {"id": case["id"], "offence": case["offence"], "expected": [f"{a} {s}" for a, s in case["expected"]],
               "language": detect_language(text), "injection_hits": len(detect_injection(text)), "chars": len(text)}
        t0 = time.time()
        raw = _llm_extract_claims_hi(sub, text)
        row["extraction_seconds"] = round(time.time() - t0, 1)
        row["hindi_check"] = raw.get("hindi_check")
        claims = raw.get("claims", [])
        row["claims"] = [{"claim_type": c.get("claim_type"), "claim_text": c.get("claim_text"),
                          "claim_text_en": c.get("claim_text_en"), "source_passage": c.get("source_passage"),
                          "language": c.get("language"), "span_verified": c.get("span_verified")} for c in claims]

        snap = {"prosecution_claims": [{"text": c.get("claim_text", ""), "text_en": c.get("claim_text_en", ""),
                                        "language": c.get("language", "")} for c in claims],
                "defence_claims": [], "incident_summary": "", "disputed_issues": [], "cited_sections": []}
        hq, eq = build_retrieval_query(snap), build_english_retrieval_query(snap)
        t1 = time.time()
        merged = search_bilingual(hq, eq, top_k=15)
        row["retrieval_seconds"] = round(time.time() - t1, 1)
        hi_only = search_persistent_index(hq, top_k=15)
        en_only = search_persistent_index(eq, top_k=15) if eq else []
        # Baseline: the whole Hindi text as one query (no LLM involved)
        raw_text = search_persistent_index(text[:800], top_k=15)
        row["queries"] = {"hindi": hq, "english": eq}
        row["top5_merged"] = brief(merged)
        row["top5_hindi_only"] = brief(hi_only)
        row["top5_english_only"] = brief(en_only)
        row["top5_raw_text_no_llm"] = brief(raw_text)
        row["expected_rank"] = {"merged": first_hit(merged, case["expected"]),
                                "hindi_only": first_hit(hi_only, case["expected"]),
                                "english_only": first_hit(en_only, case["expected"]) if en_only else None,
                                "raw_text_no_llm": first_hit(raw_text, case["expected"])}
        row["total_seconds"] = round(time.time() - t0, 1)
        row["fidelity_judgement"] = judgements.get(case["id"], "not judged")
        rows.append(row)
        print(case["id"], row["hindi_check"], row["expected_rank"], row["total_seconds"], "s", flush=True)

    def hit(key, k):
        return sum(1 for r in rows if r["expected_rank"][key] and r["expected_rank"][key] <= k)

    out = {
        "model": settings.LLM_MODEL_NAME, "backend": settings.LLM_BACKEND, "cases": len(rows),
        "summary": {
            "top5_hit_merged": hit("merged", 5), "top5_hit_hindi_only": hit("hindi_only", 5),
            "top5_hit_english_only": hit("english_only", 5), "top5_hit_raw_text_no_llm": hit("raw_text_no_llm", 5),
            "top1_hit_merged": hit("merged", 1),
            "mean_total_seconds": round(sum(r["total_seconds"] for r in rows) / len(rows), 1),
        },
        "results": rows,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out["summary"], indent=1))


if __name__ == "__main__":
    main()
