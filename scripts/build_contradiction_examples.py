"""
scripts/build_contradiction_examples.py
───────────────────────────────────────
Judge prosecution/defence factual claim pairs with the LLM and save every
judged pair to the Contradiction Examples dataset (AI-generated, unreviewed),
so a person can confirm or correct each label on the Datasets page.

With --dismiss-old, open contradiction flags created by the earlier prompt are
re-checked: a flag whose pair the new prompt does not label as a contradiction
is set to DISMISSED (not deleted). The changed flags are listed in a backup
file, and --restore re-opens them.

Usage
-----
    python scripts/build_contradiction_examples.py --cases SYN/2024/001 SYN/2024/003
    python scripts/build_contradiction_examples.py --dismiss-old
    python scripts/build_contradiction_examples.py --denial-rule
    python scripts/build_contradiction_examples.py --restore data/backups/flag_recheck_<stamp>.json
"""
import argparse
import json
import os
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django
django.setup()

from apps.cases.models import Case
from apps.datasets.models import ContradictionExample
from apps.submissions.models import Claim, ContradictionFlag, ContradictionStatus
from apps.submissions.services import (
    FLAG_LABELS, _example_exists, is_general_denial, judge_claim_pair,
    record_contradiction_example,
)


def cases_with_claims(numbers):
    qs = Case.objects.filter(submissions__claims__isnull=False).distinct()
    if numbers:
        qs = qs.filter(case_number__in=numbers)
    return list(qs.order_by("case_number"))


def judge_case(case, adapter, max_pairs):
    pros = list(Claim.objects.filter(submission__case=case, submission__party="PROSECUTION",
                                     claim_type="FACTUAL").select_related("submission"))
    defe = list(Claim.objects.filter(submission__case=case, submission__party="DEFENCE",
                                     claim_type="FACTUAL").select_related("submission"))
    labels, judged = Counter(), 0
    for a in pros:
        for b in defe:
            if judged >= max_pairs:
                return labels, judged
            if _example_exists(case, a, b):
                continue
            verdict = judge_claim_pair(a, b, case, adapter)
            record_contradiction_example(case, a, b, verdict)
            labels[verdict["label"]] += 1
            judged += 1
    return labels, judged


def label_for_flag(flag):
    texts = (flag.claim_a.claim_text, flag.claim_b.claim_text)
    ex = ContradictionExample.objects.filter(case_id=flag.case_id, text_a__in=texts,
                                             text_b__in=texts).first()
    return ex.ai_relationship_label if ex else None


def dismiss_old(cases, adapter):
    changed = []
    for flag in ContradictionFlag.objects.filter(case__in=cases, status=ContradictionStatus.OPEN) \
            .select_related("claim_a__submission", "claim_b__submission", "case"):
        label = label_for_flag(flag)
        if label is None:  # pair not judged yet (e.g. same-party pair): judge it now
            verdict = judge_claim_pair(flag.claim_a, flag.claim_b, flag.case, adapter)
            record_contradiction_example(flag.case, flag.claim_a, flag.claim_b, verdict)
            label = verdict["label"]
        if label in FLAG_LABELS:
            continue
        changed.append({"id": str(flag.id), "old_status": flag.status,
                        "old_note": flag.resolution_note, "new_label": label})
        flag.status = ContradictionStatus.DISMISSED
        flag.resolution_note = (f"Dismissed on automatic re-check with the revised contradiction "
                                f"prompt ({adapter.model_id}): judged {label}. Re-open if needed.")
        flag.save(update_fields=["status", "resolution_note"])
    return changed


def dismiss_general_denials(cases):
    """Dismiss open flags where one side is a bare denial (no LLM call)."""
    changed = []
    for flag in ContradictionFlag.objects.filter(case__in=cases, status=ContradictionStatus.OPEN) \
            .select_related("claim_a", "claim_b"):
        if not (is_general_denial(flag.claim_a.claim_text) or is_general_denial(flag.claim_b.claim_text)):
            continue
        changed.append({"id": str(flag.id), "old_status": flag.status,
                        "old_note": flag.resolution_note, "new_label": "DIFFERENT_CONTEXT"})
        flag.status = ContradictionStatus.DISMISSED
        flag.resolution_note = ("Dismissed by the general-denial rule: one claim is a blanket denial "
                                "with no specific facts, so it is a disputed issue, not a "
                                "contradiction. Re-open if needed.")
        flag.save(update_fields=["status", "resolution_note"])
    return changed


def write_backup(changed, cases, prefix):
    backup_dir = PROJECT_ROOT / "data" / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f"{prefix}_{datetime.now():%Y%m%d_%H%M%S}.json"
    backup.write_text(json.dumps(changed, indent=2), encoding="utf-8")
    still_open = ContradictionFlag.objects.filter(case__in=cases, status=ContradictionStatus.OPEN).count()
    print(f"Dismissed {len(changed)} flags, {still_open} still open. Backup: {backup}")


def restore(path):
    rows = json.loads(Path(path).read_text(encoding="utf-8"))
    for r in rows:
        ContradictionFlag.objects.filter(id=r["id"]).update(status=r["old_status"],
                                                            resolution_note=r["old_note"])
    print(f"Re-opened {len(rows)} flags from {path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", nargs="*", help="Case numbers (default: every case with claims)")
    ap.add_argument("--max-pairs", type=int, default=30, help="LLM calls per case")
    ap.add_argument("--dismiss-old", action="store_true")
    ap.add_argument("--restore", metavar="BACKUP_JSON")
    ap.add_argument("--denial-rule", action="store_true",
                    help="Only dismiss open flags where one claim is a general denial (no LLM)")
    args = ap.parse_args()
    if args.restore:
        restore(args.restore)
        return
    if args.denial_rule:
        cases = cases_with_claims(args.cases)
        write_backup(dismiss_general_denials(cases), cases, "flag_denial_rule")
        return

    from ai.llm.base_adapter import get_adapter
    adapter = get_adapter()
    print(f"LLM: {adapter.name} / {adapter.model_id}")
    cases = cases_with_claims(args.cases)
    total = Counter()
    for case in cases:
        t0 = time.time()
        labels, n = judge_case(case, adapter, args.max_pairs)
        total.update(labels)
        print(f"  {case.case_number}: judged {n} pairs in {time.time() - t0:.0f}s  {dict(labels)}", flush=True)
    print("Labels assigned:", dict(total))

    if args.dismiss_old:
        write_backup(dismiss_old(cases, adapter), cases, "flag_recheck")


if __name__ == "__main__":
    main()
