"""
scripts/restore_snapshot.py
---------------------------
Unpack data/snapshot/bns_jdss_snapshot.zip into the project root.

The snapshot holds the working database (db.sqlite3), the English and Hindi
retrieval indexes (data/faiss_index, data/faiss_index_hi) and the uploaded
synthetic case documents (media/). Sessions were removed and every password
except the five seeded demo users was disabled before the snapshot was made.

Usage
-----
    python scripts/restore_snapshot.py            # refuses to overwrite existing files
    python scripts/restore_snapshot.py --force    # overwrite db.sqlite3, indexes and media
    python scripts/create_demo_users.py           # then (re)create the demo logins
"""
import argparse
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT = ROOT / "data" / "snapshot" / "bns_jdss_snapshot.zip"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="overwrite files that already exist")
    args = ap.parse_args()
    if not SNAPSHOT.exists():
        print(f"Snapshot not found: {SNAPSHOT}")
        return 1
    with zipfile.ZipFile(SNAPSHOT) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        clashes = [n for n in names if (ROOT / n).exists()]
        if clashes and not args.force:
            print(f"{len(clashes)} file(s) already exist (for example {clashes[0]}). Use --force to overwrite.")
            return 1
        for n in names:
            target = (ROOT / n).resolve()
            if ROOT not in target.parents:  # refuse paths that escape the project
                print(f"Skipping unsafe path: {n}")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(n))
    print(f"Restored {len(names)} files from {SNAPSHOT.name}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
