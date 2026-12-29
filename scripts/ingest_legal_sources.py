"""
scripts/ingest_legal_sources.py
────────────────────────────────
Loads Acts, Sections, and Judgment placeholders from the JSON files in
sample_data/legal/ into the Django database.

Usage
-----
    # From the project root (bns-jdss/), with the virtualenv active:
    python scripts/ingest_legal_sources.py

    # Optional flags:
    python scripts/ingest_legal_sources.py --reset      # delete existing records first
    python scripts/ingest_legal_sources.py --dry-run    # parse only, no DB writes
    python scripts/ingest_legal_sources.py --data-dir path/to/other/dir

Design rules
------------
- Statutory text is NEVER fabricated. If a JSON entry is missing
  'statutory_text', that entry is skipped with a warning.
- verification_status defaults to EXTRACTED for all loaded entries.
- Existing records are updated (upsert by act_code + section_number),
  not duplicated.
- All DB errors are caught per-record so one bad entry does not abort
  the whole load.
- The script prints a summary of created / updated / skipped counts.
"""

import argparse
import json
import os
import sys
from pathlib import Path

# ── Django bootstrap ──────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django
django.setup()

from django.db import transaction
from apps.legal_sources.models import Act, Amendment, Judgment, Section

# ── Default data directory ────────────────────────────────────────────
DEFAULT_DATA_DIR = PROJECT_ROOT / "sample_data" / "legal"


# ── Helpers ───────────────────────────────────────────────────────────

def load_json(path: Path) -> list:
    """Load a JSON file and return its contents as a list."""
    if not path.exists():
        print(f"  [SKIP] File not found: {path}")
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        print(f"  [ERROR] Expected a JSON array in {path.name}")
        return []
    return data


def ingest_acts(data_dir: Path, dry_run: bool) -> dict:
    """Create or update Act records. Returns {code: Act} mapping."""
    records = load_json(data_dir / "acts.json")
    act_map = {}
    created = updated = skipped = 0

    for entry in records:
        code = entry.get("code", "").upper()
        if not code:
            print("  [SKIP] Act entry missing 'code'.")
            skipped += 1
            continue

        defaults = {
            "full_name":   entry.get("full_name", ""),
            "year":        entry.get("year", 0),
            "description": entry.get("description", ""),
            "commencement_date":         entry.get("commencement_date") or None,
            "commencement_notification": entry.get("commencement_notification", ""),
            "source_url":    entry.get("source_url", ""),
            "access_date":   entry.get("access_date") or None,
            "document_version": entry.get("document_version", ""),
        }

        if dry_run:
            print(f"  [DRY-RUN] Would upsert Act: {code}")
            act_map[code] = None
            continue

        try:
            act, was_created = Act.objects.update_or_create(
                code=code, defaults=defaults
            )
            act_map[code] = act
            if was_created:
                created += 1
                print(f"  [CREATE] Act: {code} — {act.full_name}")
            else:
                updated += 1
                print(f"  [UPDATE] Act: {code}")
        except Exception as exc:
            print(f"  [ERROR] Act {code}: {exc}")
            skipped += 1

    print(f"  Acts — created: {created}  updated: {updated}  skipped: {skipped}")
    return act_map


def ingest_sections(filename: str, data_dir: Path, act_map: dict, dry_run: bool) -> tuple:
    """Load sections from one JSON file. Returns (created, updated, skipped) counts."""
    records = load_json(data_dir / filename)
    created = updated = skipped = 0

    for entry in records:
        act_code = entry.get("act_code", "").upper()
        section_number = entry.get("section_number", "").strip()
        statutory_text = entry.get("statutory_text", "").strip()

        # Hard requirements
        if not act_code:
            print(f"  [SKIP] Section missing 'act_code' in {filename}")
            skipped += 1
            continue
        if not section_number:
            print(f"  [SKIP] Section missing 'section_number' in {filename}")
            skipped += 1
            continue
        if not statutory_text:
            print(
                f"  [SKIP] BNS/BNSS/BSA s.{section_number} — "
                f"'statutory_text' is empty. Will not fabricate text."
            )
            skipped += 1
            continue

        act = act_map.get(act_code)
        if act is None:
            print(f"  [SKIP] Act '{act_code}' not found for section {section_number}.")
            skipped += 1
            continue

        defaults = {
            "heading":        entry.get("heading", ""),
            "statutory_text": statutory_text,
            "plain_explanation": entry.get("plain_explanation", ""),
            "explanation_generated_by": entry.get("explanation_generated_by", ""),
            "ingredients":    entry.get("ingredients", []),
            "exceptions":     entry.get("exceptions", []),
            "punishment":     entry.get("punishment") or "",
            "bailable":       entry.get("bailable"),
            "cognizable":     entry.get("cognizable"),
            "replaces_ipc_section": entry.get("replaces_ipc_section", ""),
            "source_url":     entry.get("source_url", ""),
            "access_date":    entry.get("access_date") or None,
            "verification_status": entry.get(
                "verification_status", "EXTRACTED"
            ),
        }

        if dry_run:
            print(f"  [DRY-RUN] Would upsert Section: {act_code} s.{section_number}")
            continue

        try:
            with transaction.atomic():
                section, was_created = Section.objects.update_or_create(
                    act=act,
                    section_number=section_number,
                    defaults=defaults,
                )
            if was_created:
                created += 1
                print(f"  [CREATE] {act_code} s.{section_number} — {section.heading[:50]}")
            else:
                updated += 1
                print(f"  [UPDATE] {act_code} s.{section_number}")
        except Exception as exc:
            print(f"  [ERROR] {act_code} s.{section_number}: {exc}")
            skipped += 1

    return created, updated, skipped


def ingest_judgments(data_dir: Path, act_map: dict, dry_run: bool) -> tuple:
    """Load judgment placeholder records."""
    records = load_json(data_dir / "judgments.json")
    created = updated = skipped = 0

    for entry in records:
        case_title = entry.get("case_title", "").strip()
        court      = entry.get("court", "").strip()
        passage    = entry.get("relevant_passage", "").strip()

        if not case_title:
            print("  [SKIP] Judgment missing 'case_title'.")
            skipped += 1
            continue
        if not passage:
            print(f"  [SKIP] Judgment '{case_title}' has no relevant_passage. Skipping.")
            skipped += 1
            continue

        defaults = {
            "court":            court,
            "citation":         entry.get("citation", ""),
            "judgment_date":    entry.get("judgment_date") or None,
            "relevant_passage": passage,
            "legal_proposition": entry.get("legal_proposition", ""),
            "procedural_context": entry.get("procedural_context", ""),
            "source_url":       entry.get("source_url", ""),
            "access_date":      entry.get("access_date") or None,
            "verification_status": entry.get("verification_status", "UNVERIFIED"),
            "precedential_note": entry.get("precedential_note", ""),
        }

        if dry_run:
            print(f"  [DRY-RUN] Would upsert Judgment: {case_title[:60]}")
            continue

        try:
            with transaction.atomic():
                judgment, was_created = Judgment.objects.update_or_create(
                    case_title=case_title,
                    defaults=defaults,
                )
                # Link related sections
                for ref in entry.get("related_section_refs", []):
                    try:
                        a_code, s_num = ref.split(":", 1)
                        act = act_map.get(a_code.upper())
                        if act:
                            sec = Section.objects.filter(
                                act=act, section_number=s_num
                            ).first()
                            if sec:
                                judgment.related_sections.add(sec)
                    except ValueError:
                        pass

            if was_created:
                created += 1
                print(f"  [CREATE] Judgment: {case_title[:60]}")
            else:
                updated += 1
                print(f"  [UPDATE] Judgment: {case_title[:60]}")
        except Exception as exc:
            print(f"  [ERROR] Judgment '{case_title[:40]}': {exc}")
            skipped += 1

    return created, updated, skipped


def reset_legal_data():
    """Delete all existing legal knowledge base records."""
    j_count = Judgment.objects.count()
    s_count = Section.objects.count()
    a_count = Act.objects.count()
    Judgment.objects.all().delete()
    Section.objects.all().delete()
    Act.objects.all().delete()
    print(
        f"  Reset: deleted {j_count} judgments, {s_count} sections, {a_count} acts."
    )


# ── Main ──────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Ingest BNS/BNSS/BSA legal source data into the BNS-JDSS database."
    )
    parser.add_argument(
        "--data-dir",
        default=str(DEFAULT_DATA_DIR),
        help=f"Path to directory containing acts.json and *_sections.json files. "
             f"Default: {DEFAULT_DATA_DIR}",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete all existing legal source records before loading.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Parse files and validate entries without writing to the database.",
    )
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    if not data_dir.exists():
        print(f"ERROR: data directory not found: {data_dir}")
        sys.exit(1)

    print("=" * 60)
    print("BNS-JDSS Legal Source Ingestion")
    if args.dry_run:
        print("*** DRY-RUN MODE — no database writes ***")
    print(f"Data directory: {data_dir}")
    print("=" * 60)

    if args.reset and not args.dry_run:
        print("\n[RESET] Deleting existing records ...")
        reset_legal_data()

    # 1. Acts
    print("\n[1/4] Loading Acts ...")
    act_map = ingest_acts(data_dir, args.dry_run)

    # 2. BNS sections
    print("\n[2/4] Loading BNS sections ...")
    c, u, s = ingest_sections("bns_sections.json", data_dir, act_map, args.dry_run)
    print(f"  BNS — created: {c}  updated: {u}  skipped: {s}")

    # 3. BNSS sections
    print("\n[3/4] Loading BNSS sections ...")
    c, u, s = ingest_sections("bnss_sections.json", data_dir, act_map, args.dry_run)
    print(f"  BNSS — created: {c}  updated: {u}  skipped: {s}")

    # 4. BSA sections
    print("\n[3b/4] Loading BSA sections ...")
    c, u, s = ingest_sections("bsa_sections.json", data_dir, act_map, args.dry_run)
    print(f"  BSA — created: {c}  updated: {u}  skipped: {s}")

    # 5. Judgments
    print("\n[4/4] Loading Judgments ...")
    c, u, s = ingest_judgments(data_dir, act_map, args.dry_run)
    print(f"  Judgments — created: {c}  updated: {u}  skipped: {s}")

    if not args.dry_run:
        print("\n=== Ingestion complete ===")
        print(f"  Acts in DB    : {Act.objects.count()}")
        print(f"  Sections in DB: {Section.objects.count()}")
        print(f"  Judgments in DB: {Judgment.objects.count()}")
        print(
            "\nNOTE: All records have verification_status=EXTRACTED.\n"
            "A human reviewer must verify each entry against the official "
            "published text before it is treated as authoritative."
        )
    else:
        print("\n=== Dry-run complete — no changes written ===")


if __name__ == "__main__":
    main()
