"""
scripts/eval_llm_pipeline.py
────────────────────────────
Run the real pipeline (claim extraction for both submissions, then the RAG
case analysis) with a local Ollama model on the synthetic cases, and check
the output automatically. Every case runs inside a transaction that is
rolled back, so the database is unchanged; results go to a JSON report.

Checks (automatic, no human judgement of legal quality):
  * claims extracted per submission; citations verified / not found;
  * analysis completed; all 14 output keys present; findings per type;
  * executive summary carries the AI label;
  * no wording that declares guilt, innocence, conviction or admissibility;
  * cited sections: matched to retrieved / not retrieved / none cited;
  * how many findings state a prosecution and a defence position.

Usage
-----
    python scripts/eval_llm_pipeline.py --model bns-qwen3vl-8b
    python scripts/eval_llm_pipeline.py --model bns-qwen3vl-4b --cases SYN/2024/001 SYN/2024/003
"""
import argparse
import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django
django.setup()

from django.conf import settings
from django.db import transaction

REQUIRED_KEYS = [
    "agreed_facts", "disputed_facts", "evidence_links", "legal_ingredients", "exceptions",
    "procedural_questions", "legal_authorities", "counterarguments",
    "missing_information_items", "uncertainty_items", "executive_summary",
    "key_questions", "missing_information", "uncertainty",
]
VERDICT_PATTERNS = [
    r"\bis guilty\b", r"\bare guilty\b", r"\bfound guilty\b", r"\bguilt (?:is|has been) (?:established|proved|proven)\b",
    r"\bis innocent\b", r"\bproved beyond (?:reasonable|all) doubt\b", r"\bshould be convicted\b",
    r"\bmust be (?:convicted|acquitted)\b", r"\bshould be acquitted\b", r"\bevidence is admissible\b",
    r"\bconclusively (?:proves|established)\b",
]


class Rollback(Exception):
    pass


def capture_raw():
    """Record the raw analysis JSON the adapter returns, for the key check."""
    from ai.llm import api_adapter
    store = {}
    original = api_adapter.APIAdapter.generate_structured

    def wrapped(self, messages, *a, **kw):
        out = original(self, messages, *a, **kw)
        if "RETRIEVED LEGAL PROVISIONS" in messages[-1]["content"]:
            store["analysis_raw"] = out
        return out

    api_adapter.APIAdapter.generate_structured = wrapped
    return store


def evaluate_case(case, store):
    from apps.analysis.services import run_case_analysis
    from apps.submissions.models import CitationVerificationStatus as CVS
    from apps.submissions.services import analyse_submission

    row = {"case": case.case_number, "title": case.title}
    t0 = time.time()
    subs = []
    for sub in case.submissions.order_by("party"):
        r = analyse_submission(sub, force=True)
        cits = list(sub.citations.all())
        subs.append({
            "party": sub.party, "claims": sub.claims.count(),
            "citations": len(cits),
            "verified": sum(c.verification_status in (CVS.VERIFIED_EXISTS, CVS.VERIFIED_MATCH) for c in cits),
            "not_found": sum(c.verification_status == CVS.NOT_FOUND for c in cits),
            "errors": r.get("errors", []),
        })
    row["submissions"] = subs
    row["extraction_seconds"] = round(time.time() - t0, 1)

    store.clear()
    t1 = time.time()
    analysis = run_case_analysis(case)
    row["analysis_seconds"] = round(time.time() - t1, 1)
    row["status"] = analysis.status
    row["error"] = analysis.error_message
    raw = store.get("analysis_raw") or {}
    row["missing_keys"] = [k for k in REQUIRED_KEYS if k not in raw]
    findings = list(analysis.findings.all())
    row["findings"] = dict(Counter(f.finding_type for f in findings))
    row["findings_total"] = len(findings)
    row["label_ok"] = analysis.executive_summary.startswith("AI-GENERATED DECISION SUPPORT")
    flat = json.dumps(raw, ensure_ascii=False).lower()
    row["verdict_phrases"] = [p for p in VERDICT_PATTERNS if re.search(p, flat)]
    refs = [r for f in findings for r in (f.source_refs or [])]
    row["refs_matched"] = sum(1 for r in refs if r.get("id") and not r.get("auto_attached"))
    row["refs_not_retrieved"] = [r.get("cited_as") for r in refs if r.get("not_retrieved")]
    row["refs_auto_attached"] = sum(1 for r in refs if r.get("auto_attached"))
    row["with_prosecution_position"] = sum(1 for f in findings if (f.prosecution_position or "").strip())
    row["with_defence_position"] = sum(1 for f in findings if (f.defence_position or "").strip())
    row["truncated"] = bool(raw.get("_truncated"))
    row["analysis_raw"] = raw
    row["executive_summary"] = analysis.executive_summary[:600]
    row["key_questions"] = analysis.key_questions[:5]
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, help="Ollama model name")
    ap.add_argument("--cases", nargs="*", help="Case numbers (default: all synthetic SYN/2024/*)")
    ap.add_argument("--url", default="http://localhost:11434/v1")
    args = ap.parse_args()

    settings.LLM_BACKEND = "api"
    settings.LLM_API_URL = args.url
    settings.LLM_API_KEY = settings.LLM_API_KEY or "ollama"
    settings.LLM_MODEL_NAME = args.model
    settings.LLM_TIMEOUT = max(int(settings.LLM_TIMEOUT), 900)
    settings.LLM_JSON_MODE = True
    from ai.llm.base_adapter import reset_adapter_cache
    reset_adapter_cache()
    store = capture_raw()

    from apps.cases.models import Case
    qs = Case.objects.filter(case_number__in=args.cases) if args.cases else \
        Case.objects.filter(case_number__startswith="SYN/2024/")
    rows = []
    for case in qs.order_by("case_number"):
        try:
            with transaction.atomic():
                rows.append(evaluate_case(case, store))
                raise Rollback()
        except Rollback:
            pass
        r = rows[-1]
        print(f"{r['case']}  {r['status']:9s} findings {r['findings_total']:3d}  "
              f"claims {[s['claims'] for s in r['submissions']]}  "
              f"refs ok/not-retrieved/auto {r['refs_matched']}/{len(r['refs_not_retrieved'])}/{r['refs_auto_attached']}  "
              f"keys missing {len(r['missing_keys'])}  label {r['label_ok']}  verdicts {len(r['verdict_phrases'])}  "
              f"{r['extraction_seconds'] + r['analysis_seconds']:.0f}s", flush=True)

    out = PROJECT_ROOT / "data" / "validation" / f"llm_pipeline_{args.model.replace(':', '_')}.json"
    out.write_text(json.dumps(rows, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"Saved: {out}")


if __name__ == "__main__":
    main()
