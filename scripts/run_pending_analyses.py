"""
Run the case analysis and generate a report for every synthetic case that
has claims but no completed analysis yet, using the configured LLM.

    python scripts/run_pending_analyses.py
    python scripts/run_pending_analyses.py SYN/2024/002 SYN/2024/005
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

from apps.analysis.models import AnalysisStatus  # noqa: E402
from apps.analysis.services import run_case_analysis  # noqa: E402
from apps.cases.models import Case  # noqa: E402
from apps.reports.services import generate_report  # noqa: E402


def main(numbers):
    qs = Case.objects.filter(submissions__claims__isnull=False).distinct().order_by("case_number")
    qs = qs.filter(case_number__in=numbers) if numbers else qs.filter(case_number__startswith="SYN/")
    todo = [c for c in qs if not c.analyses.filter(status=AnalysisStatus.COMPLETED).exists()]
    print(f"{len(todo)} cases to analyse", flush=True)
    for case in todo:
        t0 = time.time()
        a = run_case_analysis(case=case, trigger="MANUAL", requested_by=case.created_by)
        line = (f"  {case.case_number}: analysis v{a.version} {a.status} "
                f"findings={a.findings.count()} sections={a.sections_retrieved} {time.time() - t0:.0f}s")
        if a.status == AnalysisStatus.COMPLETED:
            r = generate_report(case=case, analysis=a, requested_by=case.created_by)
            line += f"  report v{r.version} ({r.sections.count()} sections)"
        else:
            line += f"  error={a.error_message[:120]}"
        print(line, flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
