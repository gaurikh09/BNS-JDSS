"""
scripts/write_hindi_readme.py
─────────────────────────────
Write pdfs/hindi/README.md from pdfs/hindi/sources.json: source URL, retrieval
date, SHA-256, size, page count and the encoding probe per file. Refuses any
URL that is not HTTPS on an allowed government host.

Usage
-----
    python scripts/write_hindi_readme.py
"""
import hashlib
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
DIR = PROJECT_ROOT / "pdfs" / "hindi"
ALLOWED = ("egazette.gov.in", "egazette.nic.in", "indiacode.nic.in", "indiacode.gov.in",
           "mha.gov.in", "legislative.gov.in")


def allowed(url: str) -> bool:
    u = urlparse(url)
    host = u.hostname or ""
    return u.scheme == "https" and any(host == h or host.endswith("." + h) for h in ALLOWED)


def main():
    import fitz
    from ai.extraction.hindi_quality import probe_page
    src = json.loads((DIR / "sources.json").read_text(encoding="utf-8"))
    lines = ["# Official Hindi texts of BNS, BNSS and BSA, 2023", "",
             f"Retrieved {src['retrieved']}. {src['note']}", "",
             "| Act | File | Source URL | SHA-256 | Size | Pages | Text layer (probe) |",
             "|---|---|---|---|---|---|---|"]
    for code, a in src["acts"].items():
        for u in (a["url"], a["record"]):
            if not allowed(u):
                sys.exit(f"refused: {u} is not an allowed government HTTPS URL")
        p = DIR / a["file"]
        b = p.read_bytes()
        doc = fitz.open(str(p))
        verdicts = {}
        dev = 0
        for page in doc:
            t = page.get_text()
            dev += sum(1 for c in t if 0x0900 <= ord(c) <= 0x097F)
            v = probe_page(t).verdict
            verdicts[v] = verdicts.get(v, 0) + 1
        enc = (f"{verdicts}; {dev} Devanagari code points in the text layer. "
               "Producer 'Microsoft: Print To PDF': glyphs without a ToUnicode map, so the "
               "Devanagari has no usable text layer (only Latin digits and punctuation). "
               "Extracted with Tesseract 5 OCR (hin, tessdata_best).")
        lines.append(f"| {code} | {a['file']} | {a['url']} (record {a['record']}, file {a['bitstream_name']}) "
                     f"| `{hashlib.sha256(b).hexdigest()}` | {len(b):,} B | {doc.page_count} | {enc} |")
    lines += ["", "No third-party mirror was used. The PDFs are not modified."]
    (DIR / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("README written")


if __name__ == "__main__":
    main()
