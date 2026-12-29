"""
scripts/load_phase6_data.py
────────────────────────────
Generates a Phase 6 decision-support report for Case 001 using the
latest completed CaseAnalysis.

Usage
-----
    python scripts/load_phase6_data.py
    python scripts/load_phase6_data.py --force   # generate even if one exists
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
    parser = argparse.ArgumentParser(description="Generate Phase 6 report for Case 001.")
    parser.add_argument("--force", action="store_true",
                        help="Generate a new report even if one already exists.")
    args = parser.parse_args()

    from apps.cases.models import Case
    from apps.analysis.models import CaseAnalysis, AnalysisStatus
    from apps.reports.models import DecisionSupportReport
    from apps.reports.services import generate_report
    from apps.accounts.models import User, UserRole

    # Get case
    try:
        case = Case.objects.get(case_number="FIR/2024/DL/001-SYN")
    except Case.DoesNotExist:
        print("ERROR: Case 001 not found. Run earlier load scripts first.")
        sys.exit(1)

    print(f"Case: {case}")

    # Check existing report
    existing = DecisionSupportReport.objects.filter(case=case).order_by("-version").first()
    if existing and not args.force:
        print(f"\nReport already exists: v{existing.version} (id={existing.id})")
        print("Use --force to generate a new version.")
        _print_summary(existing)
        return

    # Get latest completed analysis
    analysis = (
        CaseAnalysis.objects
        .filter(case=case, status=AnalysisStatus.COMPLETED)
        .order_by("-version")
        .first()
    )
    if not analysis:
        print("ERROR: No completed analysis found. Run scripts/load_phase5_data.py first.")
        sys.exit(1)

    print(f"Using analysis: v{analysis.version} (id={analysis.id})")

    # Get or create reviewer user
    user, _ = User.objects.get_or_create(
        username="system_analyst",
        defaults={
            "email": "analyst@bns-jdss.example",
            "role": UserRole.REVIEWER,
            "first_name": "System",
            "last_name": "Analyst",
        }
    )

    print("\nGenerating 18-section decision-support report ...")
    report = generate_report(case=case, analysis=analysis, requested_by=user)

    _print_summary(report)

    # Also save HTML export to media directory
    from apps.reports.services import render_report_html
    html = render_report_html(report)
    out_dir = PROJECT_ROOT / "media" / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"report_case001_v{report.version}.html"
    out_file.write_text(html, encoding="utf-8")
    print(f"\nHTML export saved: {out_file}")


def _print_summary(report):
    sections = report.sections.order_by("section_number")
    print(f"\n{'='*60}")
    print(f"  Report v{report.version} — {report.case.case_number}")
    print(f"{'='*60}")
    print(f"  Status   : {report.get_status_display()}")
    print(f"  Title    : {report.report_title}")
    print(f"  Sections : {sections.count()}")
    print(f"\n  Section overview:")
    for s in sections:
        content_len = len(s.original_content)
        print(f"    §{s.section_number:2d} {s.section_title[:40]:40s} "
              f"[{s.get_status_display():8s}] {content_len} chars")
    print(f"\n  Disclaimer: {report.ai_disclaimer[:80]}...")
    print(f"\n  NOTE: This is AI-generated decision support. NOT a court finding.")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
