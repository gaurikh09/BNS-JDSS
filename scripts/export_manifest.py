"""
scripts/export_manifest.py
───────────────────────────
Generate a dataset version manifest recording all sources, hashes,
validation status, and export locations for reproducibility.

Usage
-----
    python scripts/export_manifest.py
    python scripts/export_manifest.py --version 2.0 --output data/manifests/
"""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from datetime import date, datetime

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django
django.setup()

from apps.legal_sources.models import Act, Section, Judgment, VerificationStatus


def main():
    parser = argparse.ArgumentParser(description="Generate dataset version manifest.")
    parser.add_argument("--version", default="1.0", help="Dataset version label.")
    parser.add_argument("--output", default="data/manifests/", help="Output directory.")
    args = parser.parse_args()

    manifest_dir = PROJECT_ROOT / args.output
    manifest_dir.mkdir(parents=True, exist_ok=True)

    # Gather source information
    acts = list(Act.objects.all())
    sections = list(Section.objects.select_related("act").all())
    judgments = list(Judgment.objects.all())

    # Build manifest
    manifest = {
        "manifest_version":  "1.0",
        "dataset_name":      "BNS-JDSS Legal Knowledge Base",
        "dataset_version":   args.version,
        "creation_date":      str(date.today()),
        "created_at":        datetime.now().isoformat(),

        # Source documents
        "source_documents": [
            {
                "act_code":          act.code,
                "act_name":          act.full_name,
                "act_year":          act.year,
                "source_url":        act.source_url,
                "document_version":  act.document_version,
                "access_date":       str(act.access_date) if act.access_date else "",
                "commencement_date":  str(act.commencement_date) if act.commencement_date else "",
            }
            for act in acts
        ],

        # Extraction code version
        "extraction_code_version": {
            "section_parser":  "1.0.0",
            "pdf_extractor":    "PyMuPDF 1.24.5",
            "docx_extractor":   "python-docx 1.1.2",
            "ingestion_script": "ingest_legal_pdf.py v1.0",
        },

        # Annotation schema version
        "annotation_schema_version": "1.0",

        # Validation summary
        "validation_summary": {
            "total_acts":      len(acts),
            "total_sections":   len(sections),
            "total_judgments": len(judgments),
            "by_verification_status": {
                "EXTRACTED":       Section.objects.filter(verification_status=VerificationStatus.EXTRACTED).count(),
                "HUMAN_REVIEWED":  Section.objects.filter(verification_status=VerificationStatus.HUMAN_REVIEWED).count(),
                "UNVERIFIED":      Section.objects.filter(verification_status=VerificationStatus.UNVERIFIED).count(),
                "SUPERSEDED":      Section.objects.filter(verification_status=VerificationStatus.SUPERSEDED).count(),
            },
            "indexed_sections": Section.objects.filter(indexed=True).count(),
            "judgments_unverified": Judgment.objects.filter(verification_status="UNVERIFIED").count(),
            "judgments_reviewed":  Judgment.objects.filter(verification_status="HUMAN_REVIEWED").count(),
        },

        # Human-review status
        "human_review_status": {
            "acts_reviewed":       sum(1 for a in acts if a.access_date),
            "sections_reviewed":   Section.objects.filter(verification_status=VerificationStatus.HUMAN_REVIEWED).count(),
            "sections_extracted":   Section.objects.filter(verification_status=VerificationStatus.EXTRACTED).count(),
            "judgments_reviewed":   Judgment.objects.filter(verification_status="HUMAN_REVIEWED").count(),
        },

        # Known limitations
        "known_limitations": [
            "Only BNS, BNSS, and BSA are currently loaded; other Acts not yet ingested.",
            "Most sections have verification_status=EXTRACTED — not yet human-reviewed.",
            "Judgment dataset is minimal (placeholder records only).",
            "FAISS vector index may not be built — retrieval may be BM25-only.",
            "Synthetic case data is for development testing only, not legal use.",
            "Annotation datasets (NER, evidence-claim, contradiction) are seed datasets — not production-grade.",
        ],

        # Export locations
        "export_locations": {
            "legal_sections_json":   "data/processed/legal_sections/legal_dataset_export.json",
            "legal_sections_jsonl":  "data/processed/legal_sections/legal_sections.jsonl",
            "legal_sections_csv":    "data/processed/legal_sections/legal_sections.csv",
            "validation_report":     "data/validation_reports/",
            "synthetic_cases":       "data/raw/synthetic_cases/",
            "manifest":              str(manifest_dir / f"manifest_v{args.version}.json"),
        },

        # Section-level details
        "sections_by_act": {
            act.code: {
                "total":      act.sections.count(),
                "reviewed":   act.sections.filter(verification_status=VerificationStatus.HUMAN_REVIEWED).count(),
                "extracted":  act.sections.filter(verification_status=VerificationStatus.EXTRACTED).count(),
                "indexed":    act.sections.filter(indexed=True).count(),
            }
            for act in acts
        },
    }

    # Compute dataset hash (hash of all section statutory_text)
    text_hasher = hashlib.sha256()
    for s in sections:
        text_hasher.update(s.statutory_text.encode("utf-8"))
    manifest["dataset_content_hash"] = text_hasher.hexdigest()[:32]

    # Save
    manifest_file = manifest_dir / f"manifest_v{args.version}.json"
    with open(manifest_file, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    print(f"\nDataset Manifest v{args.version}")
    print(f"{'='*60}")
    print(f"  Acts           : {len(acts)}")
    print(f"  Sections       : {len(sections)}")
    print(f"    Reviewed     : {manifest['validation_summary']['by_verification_status']['HUMAN_REVIEWED']}")
    print(f"    Extracted    : {manifest['validation_summary']['by_verification_status']['EXTRACTED']}")
    print(f"    Indexed      : {manifest['validation_summary']['indexed_sections']}")
    print(f"  Judgments      : {len(judgments)}")
    print(f"  Content hash   : {manifest['dataset_content_hash'][:16]}...")
    print(f"  Manifest file  : {manifest_file}")
    print(f"{'='*60}")
    print("\nNOTE: This manifest does NOT declare the dataset complete.")
    print("Run scripts/validate_legal_dataset.py for full validation.")


if __name__ == "__main__":
    main()
