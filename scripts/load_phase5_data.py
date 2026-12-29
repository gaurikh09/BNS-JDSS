"""
scripts/load_phase5_data.py
────────────────────────────
Runs the full RAG analysis pipeline on Case 001 (State vs. Sharma, Synthetic)
and prints a structured summary of the result.

Prerequisites
-------------
- Phases 1–4 data must be loaded (run earlier load scripts first).
- Legal KB must be ingested (scripts/ingest_legal_sources.py).

Usage
-----
    python scripts/load_phase5_data.py
    python scripts/load_phase5_data.py --force     # re-run even if analysis exists
"""

import argparse
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django
django.setup()


def main():
    parser = argparse.ArgumentParser(description="Run Phase 5 RAG analysis on Case 001.")
    parser.add_argument("--force", action="store_true",
                        help="Create a new analysis even if one already exists.")
    args = parser.parse_args()

    from apps.cases.models import Case
    from apps.analysis.models import CaseAnalysis, AnalysisStatus
    from apps.analysis.services import run_case_analysis
    from apps.accounts.models import User, UserRole

    # Find case
    try:
        case = Case.objects.get(case_number="FIR/2024/DL/001-SYN")
    except Case.DoesNotExist:
        print("ERROR: Case 001 not found. Run scripts/load_synthetic_case.py first.")
        sys.exit(1)

    print(f"Case: {case}")

    # Check if analysis already exists
    existing = CaseAnalysis.objects.filter(case=case, status=AnalysisStatus.COMPLETED)
    if existing.exists() and not args.force:
        a = existing.order_by("-version").first()
        print(f"\nCompleted analysis already exists: v{a.version} (id={a.id})")
        print("Use --force to create a new version.")
        _print_summary(a)
        return

    # Get or create a reviewer user for the analysis request
    user, _ = User.objects.get_or_create(
        username="system_analyst",
        defaults={
            "email":      "analyst@bns-jdss.example",
            "role":       UserRole.REVIEWER,
            "first_name": "System",
            "last_name":  "Analyst",
        }
    )

    print("\nRunning RAG analysis pipeline ...")
    from ai.llm.base_adapter import reset_adapter_cache
    reset_adapter_cache()

    analysis = run_case_analysis(
        case         = case,
        trigger      = "MANUAL",
        trigger_ref  = "Phase 5 synthetic demo",
        requested_by = user,
    )

    reset_adapter_cache()

    if analysis.status == AnalysisStatus.COMPLETED:
        print(f"\n✓ Analysis complete: v{analysis.version}")
        _print_summary(analysis)
    else:
        print(f"\n✗ Analysis FAILED: {analysis.error_message}")
        sys.exit(1)


def _print_summary(analysis):
    from apps.analysis.models import FindingType

    print(f"\n{'='*60}")
    print(f"  Analysis v{analysis.version} Summary")
    print(f"{'='*60}")
    print(f"  Status     : {analysis.get_status_display()}")
    print(f"  Stage      : {analysis.stage_at_analysis}")
    print(f"  LLM model  : {analysis.llm_model}")
    print(f"  Embedding  : {analysis.embedding_model}")
    print(f"  Sections   : {analysis.sections_retrieved} retrieved")
    print(f"  Template   : {analysis.template_version}")

    findings = analysis.findings.all()
    print(f"\n  Findings ({findings.count()} total):")
    by_type = {}
    for f in findings:
        by_type.setdefault(f.finding_type, []).append(f)
    for ftype, flist in sorted(by_type.items()):
        label = flist[0].get_finding_type_display()
        print(f"    {label:35s}: {len(flist)}")

    if analysis.executive_summary:
        print(f"\n  Executive Summary (first 300 chars):")
        print(f"  {analysis.executive_summary[:300]}")

    if analysis.key_questions:
        print(f"\n  Key Questions for Reviewer:")
        for q in analysis.key_questions[:3]:
            print(f"    • {q[:100]}")

    if analysis.uncertainty_statement:
        print(f"\n  Uncertainty Statement (first 200 chars):")
        print(f"  {analysis.uncertainty_statement[:200]}")

    print(f"\n  Disclaimer:")
    print(f"  This is AI-GENERATED decision support. NOT a court finding.")
    print(f"  NOT suitable for use in actual legal proceedings.")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
