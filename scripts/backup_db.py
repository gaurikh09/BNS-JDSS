"""
scripts/backup_db.py
────────────────────
Copy the SQLite database to data/backups/db_before_hindi_<YYYYmmdd_HHMMSS>.sqlite3
with the sqlite3 online backup API (safe while the dev server is running), and
record the path in data/backups/LAST_HINDI_BACKUP.json. The Hindi import command
refuses to write unless that record exists and the file it names exists.

Usage
-----
    python scripts/backup_db.py
"""
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BACKUP_DIR = PROJECT_ROOT / "data" / "backups"
RECORD = BACKUP_DIR / "LAST_HINDI_BACKUP.json"


def make_backup(db_path: Path = PROJECT_ROOT / "db.sqlite3", backup_dir: Path = BACKUP_DIR) -> Path:
    """Back up db_path and write the record file. Returns the backup path."""
    db_path = Path(db_path)
    if not db_path.exists():
        raise FileNotFoundError(f"database not found: {db_path}")
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = backup_dir / f"db_before_hindi_{stamp}.sqlite3"
    src = sqlite3.connect(str(db_path))
    dst = sqlite3.connect(str(dest))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    record = {
        "backup_path": str(dest),
        "source": str(db_path),
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "size_bytes": dest.stat().st_size,
    }
    (backup_dir / RECORD.name).write_text(json.dumps(record, indent=2), encoding="utf-8")
    return dest


if __name__ == "__main__":
    path = make_backup()
    print(f"Backup written: {path}")
    sys.exit(0)
