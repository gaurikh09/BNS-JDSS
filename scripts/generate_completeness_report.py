"""
scripts/generate_completeness_report.py
────────────────────────────────────────
Generate a formal dataset completeness report comparing extracted
section counts against the target counts for BNS, BNSS, BSA.

Usage:
    python scripts/generate_completeness_report.py
    python scripts/generate_completeness_report.py --output data/validation/
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from datetime import date

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django
django.setup()

from apps.legal_sources.models import (
    Act, Section, Chapter, Subsection, RetrievalChunk,
    EXPECTED_SECTION_COUNTS, EXPECTED_TOTAL_SECTIONS,
)


def get_section_numbers(act_code: str) -> list:
    """Return sorted list of extracted section numbers for an act."""
    sections = Section.objects.filter(act__code=act_code).values_list("section_number", flat=True)
    return sorted(sections, key=lambda s: int(re.match(r'\d+', s).group()) if re.match(r'\d+', s) else 0)


def find_missing_in_range(extracted: list, expected_max: int) -> list:
    """Find integer section numbers in 1..expected_max not in extracted."""
    extracted_nums = set()
    for s in extracted:
        m = re.match(r'^(\d+)$', s)
        if m:
            extracted_nums.add(int(m.group(1)))
    return sorted(set(range(1, expected_max + 1)) - extracted_nums)


def main():
    parser = argparse.ArgumentParser(description="Generate dataset completeness report.")
    parser.add_argument("--output", default="data/validation/", help="Output directory.")
    args = parser.parse_args()

    out_dir = PROJECT_ROOT / args.output
    out_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 65)
    print("  BNS-JDSS Legal Dataset Completeness Report")
    print("=" * 65)
    print(f"  Date: {date.today()}")
    print()

    acts_data = {}
    total_extracted = 0
    total_expected = EXPECTED_TOTAL_SECTIONS

    print(f"  {'Act':5s}  {'Expected':>10s}  {'Extracted':>10s}  {'Gap':>6s}  {'Status'}")
    print(f"  {'-'*5}  {'-'*10}  {'-'*10}  {'-'*6}  {'-'*20}")

    for act_code, expected in EXPECTED_SECTION_COUNTS.items():
        try:
            act = Act.objects.get(code=act_code)
        except Act.DoesNotExist:
            acts_data[act_code] = {
                "expected": expected, "actual": 0, "gap": expected,
                "missing": list(range(1, expected + 1)),
                "duplicates": [], "status": "ACT_NOT_LOADED",
            }
            print(f"  {act_code:5s}  {expected:>10d}  {'0':>10s}  {expected:>6d}  ACT_NOT_LOADED")
            continue

        extracted_nums = get_section_numbers(act_code)
        actual = len(extracted_nums)
        total_extracted += actual
        gap = expected - actual

        # Find missing (integers not present)
        missing = find_missing_in_range(extracted_nums, expected)

        # Find potential duplicates (section numbers that appear more than once)
        from django.db.models import Count
        dups = list(
            Section.objects.filter(act=act)
            .values("section_number")
            .annotate(n=Count("id"))
            .filter(n__gt=1)
            .values_list("section_number", flat=True)
        )

        # Check if skipped numbers exist in the official act (some acts genuinely skip numbers)
        if gap == 0:
            status = "COMPLETE"
        elif gap < 0:
            status = f"OVER_EXTRACTED (extra: {abs(gap)})"
        elif gap <= 10:
            status = "NEARLY_COMPLETE"
        elif gap <= 50:
            status = "PARTIAL"
        else:
            status = "INCOMPLETE"

        acts_data[act_code] = {
            "expected":     expected,
            "actual":       actual,
            "gap":          gap,
            "missing":      missing[:50],  # cap report to first 50
            "missing_count": len(missing),
            "duplicates":   list(dups),
            "status":       status,
            "chapters":     Chapter.objects.filter(act=act).count(),
            "subsections":  Subsection.objects.filter(section__act=act).count(),
            "chunks":       RetrievalChunk.objects.filter(section__act=act).count(),
        }

        status_icon = "✓" if gap == 0 else ("~" if gap < 20 else "✗")
        print(f"  {act_code:5s}  {expected:>10d}  {actual:>10d}  {gap:>6d}  {status_icon} {status}")

    print(f"  {'─'*65}")
    total_gap = total_expected - total_extracted
    status_total = "COMPLETE" if total_gap == 0 else f"INCOMPLETE (gap: {total_gap})"
    print(f"  {'TOTAL':5s}  {total_expected:>10d}  {total_extracted:>10d}  {total_gap:>6d}  {status_total}")

    print()
    print("  IMPORTANT: These counts represent sections extracted from PDFs.")
    print("  All records have status=EXTRACTED — not yet human-reviewed.")
    print("  Missing sections should be investigated against the official PDF.")
    print("  Do not fabricate records to fill gaps.")

    # Build report JSON
    report = {
        "report_type":         "dataset_completeness",
        "report_date":         str(date.today()),
        "expected_total_sections": EXPECTED_TOTAL_SECTIONS,
        "actual_total_sections":   total_extracted,
        "total_gap":              total_gap,
        "overall_status":         status_total,
        "acts": acts_data,
        "validation_status":      "PENDING_REVIEW",
        "notes": [
            "All extracted sections have verification_status=EXTRACTED.",
            "Human reviewer must verify each section against the official published text.",
            "Missing section numbers may be due to: PDF extraction gaps, genuine Act gaps, or section numbering peculiarities.",
            "Do not fabricate sections to fill missing gaps.",
            "Run validate_legal_dataset.py for full integrity checks.",
        ],
    }

    report_file = out_dir / "completeness_report.json"
    with open(report_file, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(f"\n  Report saved: {report_file}")
    print("=" * 65)

    return report


if __name__ == "__main__":
    main()
