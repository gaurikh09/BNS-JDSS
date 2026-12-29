"""
scripts/ingest_judgments.py
────────────────────────────
Ingest court judgment PDFs/DOCXs into the BNS-JDSS legal knowledge base.

Usage
-----
    python scripts/ingest_judgments.py --file judgment.pdf \\
        --court "Supreme Court of India" \\
        --case-title "State vs. X" \\
        --citation "2024 SCC OnLine SC 123" \\
        --judgment-date 2024-03-15 \\
        --source-url https://judgments.ecourts.gov.in/...

    python scripts/ingest_judgments.py --file judgment.pdf --dry-run

Design
------
1. Extracts text from the uploaded judgment document.
2. Stores the full extracted text in the Judgment model.
3. Does NOT automatically identify relevant passages — the reviewer
   marks them manually.
4. Does NOT bypass authentication or access controls on source websites.
5. Never fabricates case citations, court names, dates, or holdings.
6. All judgments start as UNVERIFIED until a reviewer confirms them.
7. Stores source hash for deduplication.
"""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from datetime import date

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")


def compute_sha256(file_path: str) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(
        description="Ingest a court judgment into the BNS-JDSS knowledge base."
    )
    parser.add_argument("--file", required=True, help="Path to the judgment PDF/DOCX.")
    parser.add_argument("--court", required=True, help="Court name.")
    parser.add_argument("--case-title", required=True, help="Case title.")
    parser.add_argument("--case-number", default="", help="Case number, if available.")
    parser.add_argument("--citation", default="", help="Neutral or reported citation.")
    parser.add_argument("--judgment-date", default="", help="Judgment date (YYYY-MM-DD).")
    parser.add_argument("--source-url", default="", help="Official source URL.")
    parser.add_argument("--procedural-stage", default="", help="Procedural stage, if identifiable.")
    parser.add_argument("--dry-run", action="store_true", help="Extract without writing to DB.")
    parser.add_argument("--reset", action="store_true", help="Delete existing judgment with same case_title.")
    args = parser.parse_args()

    file_path = Path(args.file)
    if not file_path.exists():
        print(f"ERROR: File not found: {file_path}")
        sys.exit(1)

    print("=" * 60)
    print("BNS-JDSS Judgment Ingestion Pipeline")
    print("=" * 60)
    print(f"  File         : {file_path.name}")
    print(f"  Court        : {args.court}")
    print(f"  Case title   : {args.case_title}")
    print(f"  Citation     : {args.citation or '(none)'}")
    print(f"  Source URL   : {args.source_url or '(none)'}")
    print(f"  Dry-run      : {args.dry_run}")
    print("=" * 60)

    # ── Hash ──────────────────────────────────────────────────────────
    source_hash = compute_sha256(str(file_path))
    print(f"\n[1/4] Source SHA-256: {source_hash[:16]}...")

    # ── Extract text ───────────────────────────────────────────────────
    print("\n[2/4] Extracting text ...")
    import django
    django.setup()

    from ai.extraction.extractor import extract
    mime_type = "application/pdf" if file_path.suffix.lower() == ".pdf" else \
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    extraction = extract(file_path=str(file_path), mime_type=mime_type)

    if extraction.needs_ocr:
        print("  ⚠ WARNING: Document requires OCR. Set USE_OCR=True to process.")
        sys.exit(1)

    full_text = "\n\n".join(p.text for p in extraction.pages)
    total_chars = len(full_text)
    print(f"  Extracted {extraction.page_count} page(s), {total_chars} characters.")

    if total_chars < 200:
        print("  ⚠ WARNING: Very little text extracted. The document may be scanned.")
        sys.exit(1)

    # ── Save to DB ─────────────────────────────────────────────────────
    if args.dry_run:
        print("\n[3/4] DRY-RUN — skipping database write.")
        print("\n[4/4] Skipping passage export (dry-run).")
    else:
        print("\n[3/4] Saving to database ...")
        from apps.legal_sources.models import Judgment

        if args.reset:
            Judgment.objects.filter(case_title=args.case_title).delete()

        j_date = None
        if args.judgment_date:
            try:
                j_date = date.fromisoformat(args.judgment_date)
            except ValueError:
                print(f"  ⚠ Invalid date format: {args.judgment_date}")

        judgment, created = Judgment.objects.update_or_create(
            case_title=args.case_title,
            defaults={
                "court":             args.court,
                "citation":          args.citation,
                "judgment_date":     j_date,
                "relevant_passage":  full_text[:5000],  # Store extracted text; reviewer trims
                "procedural_context": args.procedural_stage,
                "source_url":        args.source_url,
                "access_date":       date.today(),
                "verification_status": "UNVERIFIED",
            },
        )
        tag = "CREATED" if created else "UPDATED"
        print(f"  [{tag}] Judgment: {judgment.case_title}")
        print(f"  ID: {judgment.id}")
        print(f"  Status: UNVERIFIED (requires human review)")

        # ── Export ─────────────────────────────────────────────────────
        print("\n[4/4] Exporting to data/processed/judgment_passages/ ...")
        export_dir = PROJECT_ROOT / "data" / "processed" / "judgment_passages"
        export_dir.mkdir(parents=True, exist_ok=True)
        export_file = export_dir / f"judgment_{str(judgment.id)[:8]}.json"
        with open(export_file, "w", encoding="utf-8") as f:
            json.dump({
                "judgment_id":         str(judgment.id),
                "court":               judgment.court,
                "case_title":          judgment.case_title,
                "citation":            judgment.citation,
                "judgment_date":       str(judgment.judgment_date) if judgment.judgment_date else "",
                "source_url":          judgment.source_url,
                "source_hash":         source_hash,
                "page_count":          extraction.page_count,
                "total_chars":         total_chars,
                "full_text":           full_text,
                "verification_status":  "UNVERIFIED",
                "extraction_errors":   extraction.errors,
            }, f, ensure_ascii=False, indent=2)
        print(f"  Exported to: {export_file}")

    # ── Summary ────────────────────────────────────────────────────────
    print(f"\n{'='*60}")
    print("  Judgment Ingestion Summary")
    print(f"{'='*60}")
    print(f"  Status       : {'DRY-RUN' if args.dry_run else 'COMPLETED'}")
    print(f"  Pages        : {extraction.page_count}")
    print(f"  Characters   : {total_chars}")
    print(f"  Source hash  : {source_hash[:16]}...")
    print(f"{'='*60}")
    print("\nNOTE: Judgment is UNVERIFIED. A qualified reviewer must:")
    print("  1. Verify the citation against the official source")
    print("  2. Identify and mark relevant passages")
    print("  3. Confirm the court name and date")
    print("  4. Set verification_status to HUMAN_REVIEWED")


if __name__ == "__main__":
    main()
