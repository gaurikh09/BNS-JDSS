"""
Run the prompt-injection scan over documents already in the database and
store the result in CaseDocument.injection_check. New uploads are scanned
automatically; this is for documents uploaded before the check existed.

    python scripts/scan_prompt_injection.py
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django  # noqa: E402

django.setup()

from apps.documents.models import CaseDocument  # noqa: E402
from apps.documents.services import check_document_injection  # noqa: E402


def main():
    flagged = 0
    docs = CaseDocument.objects.all()
    for doc in docs:
        doc.injection_check = check_document_injection(doc)
        doc.save(update_fields=["injection_check"])
        if doc.injection_check["suspected"]:
            flagged += 1
            print(f"FLAGGED {doc.case.case_number} | {doc.title[:60]} | "
                  f"{doc.injection_check['hit_count']} hit(s)")
            for h in doc.injection_check["hits"]:
                print(f"    p.{h['page']} [{h['category']}] {h['match'][:80]}")
    print(f"Scanned {docs.count()} documents, {flagged} flagged.")


if __name__ == "__main__":
    main()
