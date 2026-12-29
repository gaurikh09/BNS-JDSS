"""
scripts/english_checksum.py
───────────────────────────
SHA-256 of the English text of every Section, over
(act.code, section_number, heading, statutory_text), plus an overall hash and
SHA-256 of the English index files in FAISS_INDEX_PATH.

Usage
-----
    python scripts/english_checksum.py --before   # writes english_checksum_before.json
    python scripts/english_checksum.py --after    # writes english_checksum_after.json and compares
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402

from apps.legal_sources.models import Section  # noqa: E402

OUT_DIR = PROJECT_ROOT / "data" / "validation"


def section_hashes() -> dict:
    rows = (
        Section.objects.select_related("act")
        .order_by("act__code", "id")
        .values_list("id", "act__code", "section_number", "heading", "statutory_text")
    )
    out = {}
    for sid, code, num, heading, text in rows:
        payload = json.dumps([code, num, heading, text], ensure_ascii=False)
        out[str(sid)] = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return out


def index_hashes() -> dict:
    root = Path(settings.FAISS_INDEX_PATH)
    out = {}
    if root.exists():
        for f in sorted(root.iterdir()):
            if f.is_file():
                out[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def snapshot() -> dict:
    secs = section_hashes()
    overall = hashlib.sha256("".join(f"{k}:{v}" for k, v in sorted(secs.items())).encode()).hexdigest()
    return {"section_count": len(secs), "overall": overall, "sections": secs, "index_files": index_hashes()}


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--before", action="store_true")
    g.add_argument("--after", action="store_true")
    args = ap.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    snap = snapshot()
    name = "english_checksum_before.json" if args.before else "english_checksum_after.json"
    (OUT_DIR / name).write_text(json.dumps(snap, indent=2), encoding="utf-8")
    print(f"sections={snap['section_count']} overall={snap['overall']}")
    for f, h in snap["index_files"].items():
        print(f"  index {f}: {h[:16]}")
    if args.after:
        before = json.loads((OUT_DIR / "english_checksum_before.json").read_text(encoding="utf-8"))
        changed = [k for k in before["sections"] if before["sections"][k] != snap["sections"].get(k)]
        idx_same = before["index_files"] == snap["index_files"]
        same = before["overall"] == snap["overall"] and not changed
        print(f"English sections identical: {same} (changed rows: {len(changed)})")
        print(f"English index files identical: {idx_same}")
        sys.exit(0 if same and idx_same else 1)


if __name__ == "__main__":
    main()
