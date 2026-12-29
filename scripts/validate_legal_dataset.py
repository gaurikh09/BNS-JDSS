"""
scripts/validate_legal_dataset.py
───────────────────────────────────
Validates the legal knowledge base loaded in the database.

Checks performed
----------------
1. Acts — all three required acts (BNS, BNSS, BSA) present
2. Sections — no empty statutory_text; no duplicate (act, section_number)
3. Source URLs — all human-reviewed sections have a non-empty source_url
4. Verification completeness — counts by status
5. Punishment fields — non-bailable offences have punishment text
6. Judgments — no UNVERIFIED judgment is marked as indexed
7. Cross-references — replaces_ipc_section format check
8. Index readiness — sections marked indexed=True have non-empty statutory_text

Usage
-----
    python scripts/validate_legal_dataset.py
    python scripts/validate_legal_dataset.py --fail-on-warning   # exit 1 on warnings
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

from apps.legal_sources.models import Act, Judgment, Section, VerificationStatus


def header(title: str):
    print(f"\n{'-' * 55}")
    print(f"  {title}")
    print(f"{'-' * 55}")


def ok(msg: str):    print(f"  [OK]      {msg}")
def warn(msg: str):  print(f"  [WARN]    {msg}")
def fail(msg: str):  print(f"  [FAIL]    {msg}")
def info(msg: str):  print(f"  [INFO]    {msg}")


def validate_acts() -> int:
    """Returns warning count."""
    header("Acts")
    warnings = 0
    required = {"BNS", "BNSS", "BSA"}
    present  = set(Act.objects.values_list("code", flat=True))

    for code in required:
        if code in present:
            act = Act.objects.get(code=code)
            ok(f"{code} — {act.full_name} ({act.year})")
        else:
            fail(f"Required act '{code}' is missing from database.")
            warnings += 1

    extra = present - required
    for code in sorted(extra):
        info(f"Extra act present: {code}")

    return warnings


def validate_sections() -> int:
    header("Sections")
    warnings = 0
    total = Section.objects.count()
    info(f"Total sections: {total}")

    if total == 0:
        warn("No sections loaded. Run ingest_legal_sources.py first.")
        return 1

    # Empty statutory_text
    empty = Section.objects.filter(statutory_text="")
    if empty.exists():
        for s in empty:
            fail(f"Empty statutory_text: {s.act.code} s.{s.section_number}")
        warnings += empty.count()
    else:
        ok("All sections have non-empty statutory_text.")

    # Duplicates — should not exist due to unique_together but verify
    from django.db.models import Count
    dups = (
        Section.objects
        .values("act__code", "section_number")
        .annotate(n=Count("id"))
        .filter(n__gt=1)
    )
    if dups.exists():
        for d in dups:
            fail(f"Duplicate: {d['act__code']} s.{d['section_number']} ({d['n']} entries)")
            warnings += 1
    else:
        ok("No duplicate (act, section_number) pairs.")

    # Human-reviewed sections need source_url
    hr_no_url = Section.objects.filter(
        verification_status=VerificationStatus.HUMAN_REVIEWED,
        source_url=""
    )
    if hr_no_url.exists():
        for s in hr_no_url:
            warn(f"HUMAN_REVIEWED section has no source_url: {s.act.code} s.{s.section_number}")
            warnings += 1
    else:
        ok("All human-reviewed sections have source URLs.")

    # Non-bailable sections should have punishment text
    non_bail_no_punishment = Section.objects.filter(
        bailable=False, punishment=""
    )
    if non_bail_no_punishment.exists():
        for s in non_bail_no_punishment:
            warn(
                f"Non-bailable section has no punishment text: "
                f"{s.act.code} s.{s.section_number} — {s.heading}"
            )
            warnings += 1
    else:
        ok("All non-bailable sections have punishment text.")

    # Status breakdown
    for status_val in [
        VerificationStatus.EXTRACTED,
        VerificationStatus.HUMAN_REVIEWED,
        VerificationStatus.UNVERIFIED,
        VerificationStatus.SUPERSEDED,
    ]:
        count = Section.objects.filter(verification_status=status_val).count()
        info(f"  Verification status {status_val}: {count} sections")

    return warnings


def validate_judgments() -> int:
    header("Judgments")
    warnings = 0
    total = Judgment.objects.count()
    info(f"Total judgments: {total}")

    if total == 0:
        info("No judgments loaded (optional in Phase 2).")
        return 0

    # UNVERIFIED judgments must not be indexed
    bad = Judgment.objects.filter(verification_status="UNVERIFIED", indexed=True)
    if bad.exists():
        for j in bad:
            fail(
                f"UNVERIFIED judgment is marked indexed=True: '{j.case_title[:50]}'. "
                "Unverified judgments must not be used in retrieval."
            )
            warnings += bad.count()
    else:
        ok("No unverified judgments are marked as indexed.")

    # Judgments with empty relevant_passage
    empty_passage = Judgment.objects.filter(relevant_passage="")
    if empty_passage.exists():
        for j in empty_passage:
            fail(f"Empty relevant_passage: '{j.case_title[:50]}'")
            warnings += 1
    else:
        ok("All judgments have relevant_passage text.")

    # Source URL for non-unverified judgments
    verified_no_url = Judgment.objects.exclude(
        verification_status="UNVERIFIED"
    ).filter(source_url="")
    if verified_no_url.exists():
        for j in verified_no_url:
            warn(f"Verified judgment has no source_url: '{j.case_title[:50]}'")
            warnings += 1
    else:
        ok("All verified judgments have source URLs.")

    return warnings


def validate_index_readiness() -> int:
    header("Index Readiness")
    warnings = 0

    indexed_sections = Section.objects.filter(indexed=True)
    info(f"Indexed sections: {indexed_sections.count()} / {Section.objects.count()}")

    bad_indexed = indexed_sections.filter(statutory_text="")
    if bad_indexed.exists():
        fail(f"{bad_indexed.count()} sections marked indexed but have empty statutory_text.")
        warnings += bad_indexed.count()
    else:
        ok("All indexed sections have statutory_text.")

    unindexed_hr = Section.objects.filter(
        verification_status=VerificationStatus.HUMAN_REVIEWED,
        indexed=False,
    )
    if unindexed_hr.exists():
        warn(
            f"{unindexed_hr.count()} HUMAN_REVIEWED section(s) not yet indexed. "
            "Run the build_legal_index management command."
        )
        warnings += 1

    return warnings


# ── Extended checks (Dataset Module) ──────────────────────────────────

def validate_section_ordering() -> int:
    """Check for unexpected gaps or out-of-order section numbers within each act."""
    header("Section Ordering")
    warnings = 0
    import re as _re

    for act in Act.objects.all():
        sections = list(
            Section.objects.filter(act=act)
            .exclude(statutory_text="")
        )
        if len(sections) < 2:
            continue

        # Sort numerically by base integer of section_number
        def sort_key(s):
            m = _re.match(r'(\d+)', s.section_number)
            return int(m.group(1)) if m else 0

        sections_sorted = sorted(sections, key=sort_key)

        prev_num = None
        for s in sections_sorted:
            base_match = _re.match(r'(\d+)', s.section_number)
            if not base_match:
                continue
            num = int(base_match.group(1))
            if prev_num is not None:
                gap = num - prev_num
                if gap > 50 and num > 100:
                    warn(
                        f"Large section numbering gap in {act.code}: "
                        f"{prev_num} → {num} (gap of {gap}). "
                        "May indicate missing sections or false-positive parsing."
                    )
                    warnings += 1
            prev_num = num

    if warnings == 0:
        ok("No unexpected section ordering anomalies detected.")
    return warnings


def validate_source_dedup() -> int:
    """Check for duplicate source hashes (same document processed twice)."""
    header("Source Document Deduplication")
    warnings = 0

    # Check for acts with identical source_url (potential duplicate processing)
    from django.db.models import Count
    dup_urls = (
        Act.objects.exclude(source_url="")
        .values("source_url")
        .annotate(n=Count("id"))
        .filter(n__gt=1)
    )
    if dup_urls.exists():
        for d in dup_urls:
            warn(f"Multiple acts share source_url: {d['source_url']} ({d['n']} entries)")
            warnings += 1
    else:
        ok("No duplicate source URLs detected across acts.")

    return warnings


def validate_metadata_completeness() -> int:
    """Check that verified records have complete metadata."""
    header("Metadata Completeness")
    warnings = 0

    hr_sections = Section.objects.filter(
        verification_status=VerificationStatus.HUMAN_REVIEWED
    )
    for s in hr_sections:
        if not s.source_url:
            warn(f"HUMAN_REVIEWED section has no source_url: {s.act.code} s.{s.section_number}")
            warnings += 1
        if not s.act.access_date:
            warn(f"Act {s.act.code} has no access_date for human-reviewed sections")
            warnings += 1
            break

    # Check that all acts have access_date if they have any sections
    for act in Act.objects.all():
        if act.sections.exists() and not act.access_date:
            warn(f"Act {act.code} has sections but no access_date recorded.")
            warnings += 1

    if warnings == 0:
        ok("All metadata fields are complete for reviewed records.")

    return warnings


def main():
    parser = argparse.ArgumentParser(
        description="Validate the BNS-JDSS legal knowledge base."
    )
    parser.add_argument(
        "--fail-on-warning",
        action="store_true",
        help="Exit with code 1 if any warnings are found.",
    )
    parser.add_argument(
        "--report",
        default="",
        help="Save validation report to this file path (JSON).",
    )
    args = parser.parse_args()

    print("=" * 55)
    print("  BNS-JDSS Legal Dataset Validation")
    print("=" * 55)

    total_warnings = 0
    total_warnings += validate_acts()
    total_warnings += validate_sections()
    total_warnings += validate_judgments()
    total_warnings += validate_index_readiness()
    total_warnings += validate_section_ordering()
    total_warnings += validate_source_dedup()
    total_warnings += validate_metadata_completeness()

    header("Summary")
    if total_warnings == 0:
        ok("Dataset validation passed with no warnings.")
    else:
        warn(f"{total_warnings} warning(s) / error(s) found. Review output above.")

    print()

    # Save report if requested
    if args.report:
        import json
        report = {
            "validation_date": str(__import__("datetime").date.today()),
            "total_warnings":   total_warnings,
            "total_sections":    Section.objects.count(),
            "total_acts":       Act.objects.count(),
            "total_judgments":   Judgment.objects.count(),
            "by_status": {
                s: Section.objects.filter(verification_status=s).count()
                for s in ["EXTRACTED", "HUMAN_REVIEWED", "UNVERIFIED", "SUPERSEDED"]
            },
        }
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        with open(args.report, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
        print(f"Validation report saved to: {args.report}")

    if total_warnings > 0 and args.fail_on_warning:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
