"""
scripts/clean_page_artifacts.py
───────────────────────────────
Remove page numbers and running page headers that leaked into Section text and
RetrievalChunk text (see ai/extraction/page_artifacts.py for the exact rules).

The default run only reports. With --apply, every changed row is first saved
to a JSON backup, and --restore puts the original text back.

Usage
-----
    python scripts/clean_page_artifacts.py                  # report only
    python scripts/clean_page_artifacts.py --apply          # back up, then change
    python scripts/clean_page_artifacts.py --restore data/backups/<file>.json
"""
import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django
django.setup()

from django.db import transaction

from ai.extraction.page_artifacts import clean_page_artifacts
from apps.legal_sources.models import RetrievalChunk, Section


def find_changes():
    """Return (section_changes, chunk_changes) as lists of (obj, old, new)."""
    sec_changes, chunk_changes = [], []
    for s in Section.objects.select_related("act"):
        new = clean_page_artifacts(s.statutory_text, s.page_start, s.page_end)
        if new != s.statutory_text:
            sec_changes.append((s, s.statutory_text, new))
    for c in RetrievalChunk.objects.select_related("section"):
        new = clean_page_artifacts(c.chunk_text, c.section.page_start, c.section.page_end)
        if new != c.chunk_text:
            chunk_changes.append((c, c.chunk_text, new))
    return sec_changes, chunk_changes


def restore(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    with transaction.atomic():
        for row in data["sections"]:
            Section.objects.filter(id=row["id"]).update(statutory_text=row["old"])
        for row in data["chunks"]:
            RetrievalChunk.objects.filter(id=row["id"]).update(chunk_text=row["old"])
    print(f"Restored {len(data['sections'])} sections and {len(data['chunks'])} chunks from {path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--restore", metavar="BACKUP_JSON")
    args = ap.parse_args()

    if args.restore:
        restore(args.restore)
        return

    sec_changes, chunk_changes = find_changes()
    removed = sum(len(o.split("\n")) - len(n.split("\n")) for _, o, n in sec_changes)
    print(f"Sections to change: {len(sec_changes)} ({removed} lines removed)")
    print(f"Chunks to change  : {len(chunk_changes)}")
    for obj, old, new in sec_changes[:3]:
        gone = [l for l in old.split("\n") if l not in new.split("\n")]
        print(f"  e.g. {obj.act.code} s.{obj.section_number}: removed {gone[:3]}")

    if not args.apply:
        print("(report only; use --apply)")
        return

    backup_dir = PROJECT_ROOT / "data" / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f"page_artifacts_{datetime.now():%Y%m%d_%H%M%S}.json"
    backup.write_text(json.dumps({
        "sections": [{"id": o.id, "old": old} for o, old, _ in sec_changes],
        "chunks": [{"id": o.id, "old": old} for o, old, _ in chunk_changes],
    }, ensure_ascii=False), encoding="utf-8")
    print(f"Backup written: {backup}")

    with transaction.atomic():
        for obj, _, new in sec_changes:
            Section.objects.filter(id=obj.id).update(statutory_text=new)
        for obj, _, new in chunk_changes:
            RetrievalChunk.objects.filter(id=obj.id).update(chunk_text=new)
    print("Done. Rebuild the index: python manage.py build_legal_index --force")


if __name__ == "__main__":
    main()
