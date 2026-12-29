"""
scripts/load_synthetic_cases_db.py
──────────────────────────────────
Load the ten synthetic cases in data/raw/synthetic_cases into the database,
with their parties and two submissions each:

  * prosecution: the FIR and the complaint (submission type COMPLAINT)
  * defence:     the defence written submission

The submission text is stored in Submission.summary, which the analysis
pipeline reads when no document is attached. The incident summary is taken
from the complainant's statement in the FIR, not from the metadata's
scenario description, which states the intended outcome of the scenario.

Existing cases (same case number) are skipped. Nothing is analysed here.

Usage
-----
    python scripts/load_synthetic_cases_db.py
"""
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

from django.db import transaction

from apps.accounts.models import User, UserRole
from apps.cases.models import Case, CaseParty
from apps.submissions.models import Submission, SubmissionParty, SubmissionType

CASES_DIR = PROJECT_ROOT / "data" / "raw" / "synthetic_cases"


def read(path):
    return path.read_text(encoding="utf-8") if path.exists() else ""


def incident_summary(fir_text):
    m = re.search(r"STATEMENT OF COMPLAINANT[^\n]*\n(.*?)(?:\nSignature of Complainant|\Z)", fir_text, re.S)
    text = (m.group(1) if m else fir_text).strip()
    return re.sub(r"\s+", " ", text)[:1000]


def user_with_role(role):
    return User.objects.filter(role=role).order_by("date_joined").first()


def main():
    # Prefer the demo accounts from create_demo_users.py, so the cases are
    # visible when logging in as "prosecution" (non-admin users only see
    # cases they created).
    prosecution_user = (User.objects.filter(username="prosecution").first()
                        or user_with_role(UserRole.PROSECUTION))
    defence_user = (User.objects.filter(username="defence").first()
                    or user_with_role(UserRole.DEFENCE))
    created = skipped = 0
    for case_dir in sorted(p for p in CASES_DIR.iterdir() if p.is_dir()):
        meta = json.loads(read(case_dir / "metadata.json"))
        if Case.objects.filter(case_number=meta["case_number"]).exists():
            skipped += 1
            continue
        fir, complaint, defence = (read(case_dir / f) for f in ("fir.txt", "complaint.txt", "defence_submission.txt"))
        with transaction.atomic():
            case = Case.objects.create(
                case_number=meta["case_number"], title=meta["title"],
                category=meta.get("category", "OTHER"), stage=meta.get("stage", "INVESTIGATION"),
                court_name=meta.get("court_name", ""), jurisdiction_state=meta.get("jurisdiction_state", ""),
                incident_date=meta.get("incident_date") or None,
                incident_location=meta.get("incident_location", ""),
                incident_summary=incident_summary(fir),
                applicable_acts=meta.get("applicable_acts", ["BNS", "BNSS", "BSA"]),
                is_synthetic=True, created_by=prosecution_user,
            )
            for p in meta.get("parties", []):
                CaseParty.objects.create(case=case, role=p["role"], name=p["name"], age=p.get("age"))
            Submission.objects.create(
                case=case, party=SubmissionParty.PROSECUTION, submission_type=SubmissionType.COMPLAINT,
                title="FIR and complaint", stage=case.stage,
                summary=f"{fir.strip()}\n\n{complaint.strip()}", filed_by=prosecution_user,
            )
            Submission.objects.create(
                case=case, party=SubmissionParty.DEFENCE, submission_type=SubmissionType.WRITTEN_SUBMISSION,
                title="Defence written submission", stage=case.stage,
                summary=defence.strip(), filed_by=defence_user,
            )
        created += 1
        print(f"  created {case.case_number}  {case.title[:60]}")
    print(f"Created {created} cases, skipped {skipped} that already existed.")


if __name__ == "__main__":
    main()
