"""
scripts/export_legal_dataset.py
─────────────────────────────────
Export approved legal-source records from the database to JSON, CSV,
or JSONL format.

Usage
-----
    python scripts/export_legal_dataset.py --format json --output data/processed/legal_sections/
    python scripts/export_legal_dataset.py --format csv --act BNS
    python scripts/export_legal_dataset.py --format jsonl --status HUMAN_REVIEWED
    python scripts/export_legal_dataset.py --format json --include-judgments

Filters:
  --act         : Limit to a specific act code (BNS, BNSS, BSA)
  --status      : Filter by verification status (EXTRACTED, HUMAN_REVIEWED, UNVERIFIED)
  --include-judgments : Also export judgment records
"""

import argparse
import csv
import json
import os
import sys
from pathlib import Path
from datetime import date

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django
django.setup()

from apps.legal_sources.models import Act, Section, Judgment, VerificationStatus


def main():
    parser = argparse.ArgumentParser(description="Export legal dataset to JSON/CSV/JSONL.")
    parser.add_argument("--format", choices=["json", "csv", "jsonl"], default="json")
    parser.add_argument("--output", default="data/processed/legal_sections/",
                        help="Output directory or file path.")
    parser.add_argument("--act", default="", help="Filter by act code (BNS/BNSS/BSA).")
    parser.add_argument("--status", default="",
                        help="Filter by verification status (EXTRACTED/HUMAN_REVIEWED/UNVERIFIED).")
    parser.add_argument("--include-judgments", action="store_true",
                        help="Also export judgment records.")
    args = parser.parse_args()

    # Build queryset
    qs = Section.objects.select_related("act")
    if args.act:
        qs = qs.filter(act__code=args.act.upper())
    if args.status:
        qs = qs.filter(verification_status=args.status.upper())

    sections = list(qs)
    print(f"Exporting {len(sections)} section(s)"
          + (f" from {args.act.upper()}" if args.act else "")
          + (f" with status {args.status}" if args.status else ""))

    # Build records
    records = [_section_to_dict(s) for s in sections]

    judgments = []
    if args.include_judgments:
        jqs = Judgment.objects.all()
        if args.status:
            jqs = jqs.filter(verification_status=args.status.upper())
        judgments = [_judgment_to_dict(j) for j in jqs]
        print(f"  Including {len(judgments)} judgment(s)")

    # Export
    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.format == "json":
        out_file = output_dir / "legal_dataset_export.json"
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump({
                "export_date": str(date.today()),
                "sections": records,
                "judgments": judgments,
                "total_sections": len(records),
                "total_judgments": len(judgments),
            }, f, ensure_ascii=False, indent=2)

    elif args.format == "jsonl":
        out_file = output_dir / "legal_sections.jsonl"
        with open(out_file, "w", encoding="utf-8") as f:
            for r in records:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        if judgments:
            j_file = output_dir / "judgments.jsonl"
            with open(j_file, "w", encoding="utf-8") as f:
                for j in judgments:
                    f.write(json.dumps(j, ensure_ascii=False) + "\n")

    elif args.format == "csv":
        out_file = output_dir / "legal_sections.csv"
        fieldnames = [
            "act_code", "act_name", "act_year", "section_number",
            "heading", "statutory_text", "punishment", "bailable",
            "cognizable", "replaces_ipc_section",
            "verification_status", "source_url", "access_date",
            "ingredients", "exceptions", "id",
        ]
        with open(out_file, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for r in records:
                # Flatten JSON fields for CSV
                row = dict(r)
                row["ingredients"] = json.dumps(r.get("ingredients", []), ensure_ascii=False)
                row["exceptions"] = json.dumps(r.get("exceptions", []), ensure_ascii=False)
                writer.writerow(row)

    print(f"\nExported to: {out_file}")
    print(f"  Sections: {len(records)}")
    if judgments:
        print(f"  Judgments: {len(judgments)}")


def _section_to_dict(s: Section) -> dict:
    return {
        "id":                    str(s.id),
        "act_code":              s.act.code,
        "act_name":              s.act.full_name,
        "act_year":              s.act.year,
        "section_number":        s.section_number,
        "heading":               s.heading,
        "statutory_text":        s.statutory_text,
        "plain_explanation":     s.plain_explanation,
        "explanation_generated_by": s.explanation_generated_by,
        "ingredients":           s.ingredients,
        "exceptions":            s.exceptions,
        "punishment":            s.punishment,
        "bailable":              s.bailable,
        "cognizable":            s.cognizable,
        "replaces_ipc_section":  s.replaces_ipc_section,
        "verification_status":   s.verification_status,
        "verified_by":           s.verified_by,
        "verified_at":           str(s.verified_at) if s.verified_at else "",
        "source_url":            s.source_url,
        "access_date":           str(s.access_date) if s.access_date else "",
        "indexed":               s.indexed,
        "created_at":            str(s.created_at),
        "updated_at":            str(s.updated_at),
    }


def _judgment_to_dict(j: Judgment) -> dict:
    return {
        "id":                    str(j.id),
        "court":                  j.court,
        "case_title":             j.case_title,
        "citation":              j.citation,
        "judgment_date":         str(j.judgment_date) if j.judgment_date else "",
        "relevant_passage":       j.relevant_passage,
        "legal_proposition":     j.legal_proposition,
        "procedural_context":     j.procedural_context,
        "source_url":            j.source_url,
        "access_date":           str(j.access_date) if j.access_date else "",
        "verification_status":   j.verification_status,
        "precedential_note":     j.precedential_note,
        "indexed":               j.indexed,
        "related_sections":      [str(s.id) for s in j.related_sections.all()],
        "created_at":            str(j.created_at),
    }


if __name__ == "__main__":
    main()
