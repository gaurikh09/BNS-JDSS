"""
scripts/ingest_legal_pdf.py
────────────────────────────
End-to-end legal document ingestion pipeline:
  1. Accept a local PDF or DOCX file
  2. Extract text using the existing ai/extraction pipeline
  3. Parse sections using ai/extraction/section_parser
  4. Upsert structured records into the legal_sources DB models
  5. Save a processing summary and exportable JSON

Usage
-----
    python scripts/ingest_legal_pdf.py --file path/to/bns.pdf \\
        --act-code BNS --act-name "Bharatiya Nyaya Sanhita" \\
        --act-year 2023 --source-url https://www.indiacode.nic.in/... \\
        --source-version "As published — No. 45 of 2023"

    python scripts/ingest_legal_pdf.py --file doc.docx --act-code BNSS --dry-run
    python scripts/ingest_legal_pdf.py --file bns.pdf --act-code BNS --reset

The script:
- Computes SHA-256 of the source file for dedup.
- Detects scanned PDFs (needs_ocr) and warns.
- Flags uncertain section boundaries for manual review.
- Never fabricates missing sections.
- Saves a processing report to data/validation_reports/.
- Exports parsed records to data/processed/legal_sections/.
"""

import argparse
import hashlib
import json
import logging
import os
import sys
from pathlib import Path
from datetime import date

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

logger = logging.getLogger(__name__)


def compute_sha256(file_path: str) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(
        description="Ingest a legal PDF/DOCX into the BNS-JDSS legal knowledge base."
    )
    parser.add_argument("--file", required=True, help="Path to the PDF or DOCX file.")
    parser.add_argument("--act-code", required=True, help="Act code: BNS, BNSS, BSA, or OTHER.")
    parser.add_argument("--act-name", required=True, help="Full Act name, e.g. 'Bharatiya Nyaya Sanhita'.")
    parser.add_argument("--act-year", type=int, required=True, help="Year of the Act, e.g. 2023.")
    parser.add_argument("--source-url", default="", help="Official source URL.")
    parser.add_argument("--source-version", default="", help="Document version identifier.")
    parser.add_argument("--commencement-date", default="", help="Commencement date (YYYY-MM-DD).")
    parser.add_argument("--dry-run", action="store_true", help="Parse and validate without writing to DB.")
    parser.add_argument("--reset", action="store_true", help="Delete existing sections for this act before loading.")
    parser.add_argument("--export", action="store_true", default=True,
                        help="Export parsed records to data/processed/legal_sections/.")
    args = parser.parse_args()

    file_path = Path(args.file)
    if not file_path.exists():
        print(f"ERROR: File not found: {file_path}")
        sys.exit(1)

    print("=" * 60)
    print("BNS-JDSS Legal PDF Ingestion Pipeline")
    print("=" * 60)
    print(f"  File        : {file_path.name}")
    print(f"  Act code    : {args.act_code}")
    print(f"  Act name    : {args.act_name}")
    print(f"  Act year    : {args.act_year}")
    print(f"  Source URL  : {args.source_url or '(not provided)'}")
    print(f"  Source ver. : {args.source_version or '(not provided)'}")
    print(f"  Dry-run     : {args.dry_run}")
    print("=" * 60)

    # ── Step 1: Compute source hash ────────────────────────────────────
    source_hash = compute_sha256(str(file_path))
    print(f"\n[1/5] Source SHA-256: {source_hash[:16]}...")

    # ── Step 2: Extract text ───────────────────────────────────────────
    print("\n[2/5] Extracting text ...")
    import django
    django.setup()

    from ai.extraction.extractor import extract
    mime_type = "application/pdf" if file_path.suffix.lower() == ".pdf" else \
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    extraction = extract(file_path=str(file_path), mime_type=mime_type)

    if extraction.needs_ocr:
        print("  ⚠ WARNING: Document appears to require OCR (no text layer found).")
        print("  Set USE_OCR=True and install easyocr to process scanned documents.")
        print("  Skipping section parsing for OCR-required document.")
        _save_report(args, source_hash, extraction, None, status="NEEDS_OCR")
        sys.exit(1)

    if extraction.errors:
        print(f"  Extraction completed with {len(extraction.errors)} error(s):")
        for e in extraction.errors:
            print(f"    - {e}")

    pages_text = [p.text for p in extraction.pages]
    total_chars = sum(len(p.text) for p in extraction.pages)
    print(f"  Extracted {extraction.page_count} page(s), {total_chars} characters.")

    if total_chars < 100:
        print("  ⚠ WARNING: Very little text extracted. The document may be scanned or corrupted.")
        _save_report(args, source_hash, extraction, None, status="INSUFFICIENT_TEXT")
        sys.exit(1)

    # ── Step 3: Pre-flight structure check ──────────────────────────────
    print("\n[3/5] Detecting document structure ...")
    from ai.extraction.section_parser import detect_document_structure
    structure = detect_document_structure(pages_text)
    print(f"  Estimated sections : {structure['estimated_section_count']}")
    print(f"  Has subsections    : {structure['has_subsections']}")
    print(f"  Has explanations    : {structure['has_explanations']}")
    print(f"  Has provisos        : {structure['has_provisos']}")
    print(f"  Has schedules       : {structure['has_schedules']}")

    if not structure["has_sections"]:
        print("  ⚠ WARNING: No section boundaries detected. The document may use a")
        print("    non-standard format or may be a table of contents / index.")
        print("  Proceeding with full parse to check for alternative patterns...")

    # ── Step 4: Parse sections ─────────────────────────────────────────
    print("\n[4/5] Parsing sections ...")
    from ai.extraction.section_parser import parse_legal_text, to_export_records

    parse_result = parse_legal_text(
        pages_text=pages_text,
        act_code=args.act_code,
    )

    print(f"  Parsed {parse_result.section_count} section(s).")
    print(f"  Uncertain boundaries: {parse_result.uncertain_count}")
    if parse_result.errors:
        print(f"  Errors: {len(parse_result.errors)}")
        for e in parse_result.errors:
            print(f"    - {e}")
    if parse_result.warnings:
        print(f"  Warnings: {len(parse_result.warnings)}")
        for w in parse_result.warnings:
            print(f"    - {w}")

    if parse_result.section_count == 0:
        print("\n  ⚠ No sections parsed. Saving report and exiting.")
        _save_report(args, source_hash, extraction, parse_result, status="NO_SECTIONS")
        sys.exit(1)

    # Convert to export records
    records = to_export_records(
        parse_result, act_code=args.act_code, act_year=args.act_year,
        source_url=args.source_url, source_hash=source_hash,
        source_version=args.source_version,
    )

    # ── Step 5: Upsert to DB ───────────────────────────────────────────
    if args.dry_run:
        print("\n[5/5] DRY-RUN — skipping database writes.")
    else:
        print("\n[5/5] Upserting to database ...")
        _upsert_to_db(args, records, source_hash)

    # ── Export ─────────────────────────────────────────────────────────
    if args.export:
        export_path = PROJECT_ROOT / "data" / "processed" / "legal_sections"
        export_path.mkdir(parents=True, exist_ok=True)
        export_file = export_path / f"{args.act_code.lower()}_sections_parsed.json"
        with open(export_file, "w", encoding="utf-8") as f:
            json.dump(records, f, ensure_ascii=False, indent=2)
        print(f"\n  Exported {len(records)} records to {export_file}")

    # ── Save report ─────────────────────────────────────────────────────
    _save_report(args, source_hash, extraction, parse_result, status="COMPLETED")

    # ── Summary ─────────────────────────────────────────────────────────
    print(f"\n{'='*60}")
    print("  Ingestion Summary")
    print(f"{'='*60}")
    print(f"  Status              : {'DRY-RUN' if args.dry_run else 'COMPLETED'}")
    print(f"  Source file         : {file_path.name}")
    print(f"  Source hash         : {source_hash[:16]}...")
    print(f"  Pages extracted     : {extraction.page_count}")
    print(f"  Total characters    : {total_chars}")
    print(f"  Sections parsed     : {parse_result.section_count}")
    print(f"  Uncertain sections  : {parse_result.uncertain_count}")
    print(f"  Extraction errors   : {len(extraction.errors)}")
    print(f"  Parse errors        : {len(parse_result.errors)}")
    print(f"  Parse warnings      : {len(parse_result.warnings)}")
    print(f"  Estimated sections  : {structure['estimated_section_count']}")
    print(f"{'='*60}")
    print("\nNOTE: All records have verification_status=EXTRACTED.")
    print("A human reviewer must verify each section against the official")
    print("published text before it is treated as authoritative.")


def _upsert_to_db(args, records: list, source_hash: str):
    """Upsert parsed records into the legal_sources DB models."""
    from apps.legal_sources.models import Act, Section, VerificationStatus

    act_code = args.act_code.upper()
    act_name = args.act_name
    act_year = args.act_year

    # Create or update the Act
    if args.reset:
        Section.objects.filter(act__code=act_code).delete()

    act, act_created = Act.objects.update_or_create(
        code=act_code,
        defaults={
            "full_name":               act_name,
            "year":                    act_year,
            "source_url":              args.source_url,
            "document_version":        args.source_version,
            "commencement_date":       args.commencement_date or None,
            "access_date":             date.today(),
        },
    )
    print(f"  Act: {act.code} ({'created' if act_created else 'updated'})")

    created = updated = skipped = 0
    for rec in records:
        sec_num = rec["section_number"]
        statutory_text = rec["exact_text"].strip()
        if not statutory_text:
            print(f"  [SKIP] {act_code} s.{sec_num} — empty text")
            skipped += 1
            continue

        vstatus = VerificationStatus.UNVERIFIED if rec["extraction_status"] == "UNCERTAIN" \
                  else VerificationStatus.EXTRACTED

        section, was_created = Section.objects.update_or_create(
            act=act,
            section_number=sec_num,
            defaults={
                "heading":            rec["section_heading"],
                "statutory_text":     statutory_text,
                "source_url":         args.source_url,
                "verification_status": vstatus,
            },
        )
        if was_created:
            created += 1
        else:
            updated += 1

    print(f"  Sections — created: {created}  updated: {updated}  skipped: {skipped}")


def _save_report(args, source_hash, extraction, parse_result, status: str):
    """Save a processing report to data/validation_reports/."""
    report_dir = PROJECT_ROOT / "data" / "validation_reports"
    report_dir.mkdir(parents=True, exist_ok=True)

    report = {
        "ingestion_date":      str(date.today()),
        "source_file":         Path(args.file).name,
        "source_hash":         source_hash,
        "act_code":            args.act_code,
        "act_name":            args.act_name,
        "act_year":            args.act_year,
        "source_url":          args.source_url,
        "source_version":      args.source_version,
        "status":              status,
        "extraction": {
            "page_count":      extraction.page_count if extraction else 0,
            "needs_ocr":       extraction.needs_ocr if extraction else False,
            "errors":          extraction.errors if extraction else [],
            "total_chars":     sum(len(p.text) for p in extraction.pages) if extraction else 0,
        },
        "parsing": {
            "section_count":    parse_result.section_count if parse_result else 0,
            "uncertain_count":  parse_result.uncertain_count if parse_result else 0,
            "errors":           parse_result.errors if parse_result else [],
            "warnings":         parse_result.warnings if parse_result else [],
            "parser_version":   parse_result.parser_version if parse_result else "",
        } if parse_result else {},
    }

    report_file = report_dir / f"{args.act_code.lower()}_ingestion_report.json"
    with open(report_file, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"\n  Report saved: {report_file}")


if __name__ == "__main__":
    main()
