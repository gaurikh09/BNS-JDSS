"""
scripts/load_phase4_data.py
────────────────────────────
Loads Phase 4 synthetic submissions for Case 001 via Django ORM and runs
the full analysis pipeline on each (claim extraction, citation verification,
contradiction detection).

Usage
-----
    python scripts/load_phase4_data.py
    python scripts/load_phase4_data.py --reset
"""

import argparse
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django
django.setup()


def main():
    parser = argparse.ArgumentParser(description="Load Phase 4 synthetic submission data.")
    parser.add_argument("--reset", action="store_true",
                        help="Delete existing submissions for case 001 first.")
    parser.add_argument("--no-analyse", action="store_true",
                        help="Skip the analysis pipeline (load submissions only).")
    args = parser.parse_args()

    from apps.cases.models import Case
    from apps.submissions.models import Submission

    data_file = (
        PROJECT_ROOT / "sample_data" / "synthetic_cases"
        / "case_001_state_vs_sharma" / "submissions.json"
    )

    if not data_file.exists():
        print(f"ERROR: Data file not found: {data_file}")
        sys.exit(1)

    with open(data_file, encoding="utf-8") as f:
        data = json.load(f)

    try:
        case = Case.objects.get(case_number=data["case_number"])
    except Case.DoesNotExist:
        print(f"ERROR: Case '{data['case_number']}' not found.")
        print("Run the earlier load scripts first.")
        sys.exit(1)

    print(f"Loading Phase 4 data for: {case}")

    if args.reset:
        n = Submission.objects.filter(case=case).count()
        Submission.objects.filter(case=case).delete()
        print(f"  Reset: deleted {n} submissions.")

    from apps.accounts.models import User, UserRole
    # Find or create a filing user per party
    def get_user(role_val, username, email):
        u, _ = User.objects.get_or_create(
            username=username,
            defaults={"email": email, "role": role_val,
                      "first_name": username, "last_name": "(Synthetic)"},
        )
        return u

    pros_user = get_user(UserRole.PROSECUTION, "prosecution_counsel", "pros@bns-jdss.example")
    def_user  = get_user(UserRole.DEFENCE,     "defence_counsel",     "def@bns-jdss.example")

    print("\n[1/1] Loading submissions ...")
    for entry in data.get("submissions", []):
        party = entry["party"]
        filing_user = pros_user if party == "PROSECUTION" else def_user

        sub, created = Submission.objects.get_or_create(
            case=case,
            party=party,
            submission_type=entry["submission_type"],
            version=1,
            defaults={
                "title":      entry.get("title", ""),
                "filed_date": entry.get("filed_date"),
                "stage":      entry.get("stage", ""),
                "summary":    entry.get("summary", ""),
                "filed_by":   filing_user,
            },
        )
        tag = "CREATE" if created else "SKIP (exists)"
        print(f"  [{tag}] {sub}")

        if created and not args.no_analyse:
            # Store the full text as the summary so the pipeline can use it
            # (In production the document would be uploaded; here we inline it)
            full_text = entry.get("full_text", entry.get("summary", ""))
            if full_text:
                sub.summary = full_text
                sub.save(update_fields=["summary"])

            print(f"    Running analysis pipeline ...")
            from apps.submissions.services import analyse_submission
            result = analyse_submission(sub)
            print(f"    Claims: {result.get('claims_found', 0)}  "
                  f"Citations: {result.get('citations_found', 0)}  "
                  f"Contradictions: {result.get('contradictions_found', 0)}")
            if result.get("errors"):
                for e in result["errors"]:
                    print(f"    WARNING: {e}")

    print("\n=== Phase 4 data load complete ===")
    total_subs  = Submission.objects.filter(case=case).count()
    total_claims = 0
    total_cits   = 0
    for s in Submission.objects.filter(case=case):
        total_claims += s.claims.count()
        total_cits   += s.citations.count()

    from apps.submissions.models import ContradictionFlag
    total_contra = ContradictionFlag.objects.filter(case=case).count()

    print(f"  Submissions:    {total_subs}")
    print(f"  Claims:         {total_claims}")
    print(f"  Citations:      {total_cits}")
    print(f"  Contradictions: {total_contra}")


if __name__ == "__main__":
    main()
