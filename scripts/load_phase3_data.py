"""
scripts/load_phase3_data.py
────────────────────────────
Loads Phase 3 synthetic evidence and witness data for Case 001 directly
via Django ORM (no HTTP server needed).

Usage
-----
    python scripts/load_phase3_data.py
    python scripts/load_phase3_data.py --reset    # delete existing Phase 3 data first
"""

import argparse
import json
import os
import sys
from pathlib import Path
from datetime import datetime

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django
django.setup()


def main():
    parser = argparse.ArgumentParser(description="Load Phase 3 synthetic evidence and witness data.")
    parser.add_argument("--reset", action="store_true", help="Delete existing evidence/witnesses for case 001 first.")
    args = parser.parse_args()

    from apps.cases.models import Case
    from apps.evidence.models import (
        EvidenceItem, ChainOfCustodyEvent, EvidenceCategory,
        EvidenceProceduralStatus, PartyReliance
    )
    from apps.witnesses.models import Witness, WitnessStatement, WitnessRole, WitnessPartyAlignment, ExaminationType

    data_file = PROJECT_ROOT / "sample_data" / "synthetic_cases" / "case_001_state_vs_sharma" / "evidence_and_witnesses.json"

    if not data_file.exists():
        print(f"ERROR: Data file not found: {data_file}")
        sys.exit(1)

    with open(data_file, encoding="utf-8") as f:
        data = json.load(f)

    # Find the case
    try:
        case = Case.objects.get(case_number=data["case_number"])
    except Case.DoesNotExist:
        print(f"ERROR: Case '{data['case_number']}' not found in DB.")
        print("Run scripts/load_synthetic_case.py first.")
        sys.exit(1)

    print(f"Loading Phase 3 data for: {case}")

    if args.reset:
        ev_count = EvidenceItem.objects.filter(case=case).count()
        wi_count = Witness.objects.filter(case=case).count()
        EvidenceItem.objects.filter(case=case).delete()
        Witness.objects.filter(case=case).delete()
        print(f"  Reset: deleted {ev_count} evidence items, {wi_count} witnesses.")

    # ── Evidence items ──────────────────────────────────────────────────
    print("\n[1/2] Loading evidence items ...")
    for entry in data.get("evidence_items", []):
        item, created = EvidenceItem.objects.update_or_create(
            case=case,
            evidence_ref=entry["evidence_ref"],
            defaults={
                "category":            entry.get("category", "OTHER"),
                "description":         entry.get("description", ""),
                "source_description":  entry.get("source_description", ""),
                "collected_by":        entry.get("collected_by", ""),
                "collection_date":     entry.get("collection_date") or None,
                "collection_location": entry.get("collection_location", ""),
                "procedural_status":   entry.get("procedural_status", "UPLOADED"),
                "party_relying":       entry.get("party_relying", "UNDETERMINED"),
                "supporting_arguments": entry.get("supporting_arguments", ""),
                "opposing_arguments":  entry.get("opposing_arguments", ""),
            }
        )
        tag = "CREATE" if created else "UPDATE"
        print(f"  [{tag}] {item.evidence_ref} — {item.get_category_display()}")

        # Chain of custody events
        for ev in entry.get("custody_events", []):
            dt = datetime.fromisoformat(ev["event_date"])
            # Make timezone-aware if USE_TZ is True
            from django.utils import timezone as tz
            if django.conf.settings.USE_TZ and dt.tzinfo is None:
                import zoneinfo
                dt = dt.replace(tzinfo=zoneinfo.ZoneInfo("Asia/Kolkata"))

            ChainOfCustodyEvent.objects.get_or_create(
                evidence=item,
                event_type=ev["event_type"],
                event_date=dt,
                actor=ev.get("actor", ""),
                defaults={
                    "from_custodian":    ev.get("from_custodian", ""),
                    "to_custodian":      ev.get("to_custodian", ""),
                    "location":          ev.get("location", ""),
                    "description":       ev.get("description", ""),
                    "reference_document": ev.get("reference_document", ""),
                }
            )

    # ── Witnesses ────────────────────────────────────────────────────────
    print("\n[2/2] Loading witnesses ...")
    for entry in data.get("witnesses", []):
        witness, created = Witness.objects.update_or_create(
            case=case,
            name=entry["name"],
            defaults={
                "age":                  entry.get("age"),
                "role":                 entry.get("role", "OTHER"),
                "party_alignment":      entry.get("party_alignment", "UNDETERMINED"),
                "relationship_to_case": entry.get("relationship_to_case", ""),
                "is_protected":         entry.get("is_protected", False),
            }
        )
        tag = "CREATE" if created else "UPDATE"
        print(f"  [{tag}] {witness.name} [{witness.get_role_display()}]")

        for stmt in entry.get("statements", []):
            exam_type = stmt["examination_type"]
            last = WitnessStatement.objects.filter(
                witness=witness, examination_type=exam_type
            ).order_by("-version_number").first()
            version = (last.version_number + 1) if last else 1

            WitnessStatement.objects.get_or_create(
                witness=witness,
                examination_type=exam_type,
                version_number=version,
                defaults={
                    "statement_text": stmt.get("statement_text", ""),
                    "statement_date": stmt.get("statement_date") or None,
                    "recorded_by":    stmt.get("recorded_by", ""),
                }
            )
            print(f"    Statement: {exam_type} v{version}")

    print("\n=== Phase 3 data load complete ===")
    print(f"  Evidence items: {EvidenceItem.objects.filter(case=case).count()}")
    print(f"  Witnesses:      {Witness.objects.filter(case=case).count()}")
    print(f"  Statements:     {WitnessStatement.objects.filter(witness__case=case).count()}")


if __name__ == "__main__":
    main()
