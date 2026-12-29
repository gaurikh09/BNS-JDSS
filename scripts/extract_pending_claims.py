"""
Run claim extraction (the submission pipeline) for every submission of the
synthetic cases that has no claims yet, using the configured LLM.

    python scripts/extract_pending_claims.py                 # all SYN/ cases
    python scripts/extract_pending_claims.py SYN/2024/002    # selected cases

Submissions that already have claims are skipped, so the script can be
re-run after an interruption.
"""

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django  # noqa: E402

django.setup()

from apps.submissions.models import Submission  # noqa: E402
from apps.submissions.services import analyse_submission  # noqa: E402


def main(case_numbers):
    qs = Submission.objects.select_related("case").order_by("case__case_number", "party")
    qs = qs.filter(case__case_number__in=case_numbers) if case_numbers \
        else qs.filter(case__case_number__startswith="SYN/")
    todo = [s for s in qs if not s.claims.exists()]
    print(f"{len(todo)} submissions without claims", flush=True)
    t_all = time.time()
    for s in todo:
        t0 = time.time()
        r = analyse_submission(s, force=True)
        print(f"  {s.case.case_number} {s.party:<11} claims={r.get('claims_found', 0):>2} "
              f"citations={r.get('citations_found', 0):>2} flags={r.get('contradictions_found', 0)} "
              f"{time.time() - t0:5.0f}s  errors={r.get('errors')}", flush=True)
    print(f"Done in {time.time() - t_all:.0f}s", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
