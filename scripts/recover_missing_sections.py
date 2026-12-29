"""
scripts/recover_missing_sections.py
──────────────────────────────────────
Targeted recovery pass for sections that exist in the PDF but were
missed by the main extractor.

Uses a more permissive regex approach — extracts a window of text
around each detected section boundary and saves it.

Usage:
    python scripts/recover_missing_sections.py --act BNS
    python scripts/recover_missing_sections.py --all
"""

import argparse
import os
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django
django.setup()

from apps.legal_sources.models import Act, Section, VerificationStatus


ACT_PDFS = {
    "BNS":  "pdfs/bns.pdf",
    "BNSS": "pdfs/bnss.pdf",
    "BSA":  "pdfs/bsa.pdf",
}

EXPECTED = {"BNS": 358, "BNSS": 531, "BSA": 170}


def get_missing(act_code: str) -> list:
    """Get list of integer section numbers missing from DB."""
    present = set()
    for s in Section.objects.filter(act__code=act_code):
        m = re.match(r'^(\d+)$', s.section_number)
        if m:
            present.add(int(m.group(1)))
    return sorted(set(range(1, EXPECTED[act_code] + 1)) - present)


def extract_section_from_pdf(pdf_path: str, sec_num: int) -> dict | None:
    """
    Extract a specific section number from the PDF using a targeted
    permissive search.

    Tries multiple patterns to handle different formatting:
    1. Standard: "N. Heading.—Body"
    2. BNSS-caps: "N. ALL CAPS HEADING\nbody"
    3. Continuation: "N. Heading\nbody continues..."
    """
    try:
        import fitz
    except ImportError:
        raise RuntimeError("PyMuPDF not installed")

    doc = fitz.open(pdf_path)
    # Get all text with page numbers
    pages_text = []
    for i, page in enumerate(doc):
        pages_text.append((i + 1, page.get_text("text")))
    doc.close()

    full_text = "\n".join(t for _, t in pages_text)

    # Build page offset map
    page_offsets = []
    offset = 0
    for pg_num, text in pages_text:
        page_offsets.append((offset, pg_num))
        offset += len(text) + 1

    def find_page(off: int) -> int:
        for i in range(len(page_offsets) - 1, -1, -1):
            if off >= page_offsets[i][0]:
                return page_offsets[i][1]
        return 1

    # Patterns from most specific to most permissive
    patterns = [
        # Standard inline with em-dash
        re.compile(
            r'(?:^|\n)' + str(sec_num) + r'\.\s+'
            r'([A-Za-z][^\n.—\u2014\u0097]{3,300}?)'
            r'[.—\u2014\u0097\-–][\-–]?\s*'
            r'(.{20,})',
            re.MULTILINE | re.DOTALL
        ),
        # BNSS ALL-CAPS + continuation
        re.compile(
            r'(?:^|\n)' + str(sec_num) + r'\.\s+'
            r'([A-Z][A-Z ,\(\)\[\]\-\./]{3,300}?)'
            r'\d{0,4}\s*\n'
            r'(.{20,})',
            re.MULTILINE | re.DOTALL
        ),
        # Flexible: just find the section number and take following text
        re.compile(
            r'(?:^|\n)' + str(sec_num) + r'\.'
            r'\s*([^\n]{5,300})\n'
            r'(.{30,})',
            re.MULTILINE | re.DOTALL
        ),
    ]

    for pattern in patterns:
        for m in pattern.finditer(full_text):
            heading = m.group(1).strip().rstrip(".")
            body_start = m.end() - len(m.group(2))

            # Find where this section ends (next section boundary)
            next_section = re.search(
                r'\n\d{1,3}[A-Z]?\.\s+[A-Za-z]',
                full_text[body_start:body_start + 5000]
            )
            body_end = body_start + (next_section.start() if next_section else 3000)
            body = full_text[body_start:body_end].strip()

            # Clean up artifacts
            body = re.sub(r'^\d{1,3}\s*\n', '', body).strip()
            body = re.sub(r'\n\d{1,3}\s+(Earlier|Section|CrPC)\s+.+$', '', body, flags=re.MULTILINE).strip()

            if len(body) >= 25:
                return {
                    "section_number":    str(sec_num),
                    "heading":           heading,
                    "statutory_text":    body,
                    "page_start":        find_page(m.start()),
                    "page_end":          find_page(body_end),
                    "is_uncertain":      False,
                    "uncertainty_reason": "",
                }

    return None


def recover_act(act_code: str) -> dict:
    """Recover missing sections for one act."""
    print(f"\n{'='*55}")
    print(f"  Recovering missing sections: {act_code}")
    print(f"{'='*55}")

    missing = get_missing(act_code)
    print(f"  Missing count: {len(missing)}")
    if not missing:
        print("  Nothing to recover.")
        return {"act": act_code, "recovered": 0, "still_missing": 0,
                "still_missing_nums": [], "total_in_db": Section.objects.filter(act__code=act_code).count()}

    act = Act.objects.get(code=act_code)
    pdf_path = str(PROJECT_ROOT / ACT_PDFS[act_code])

    # Pre-load ALL text once
    try:
        import fitz
    except ImportError:
        raise RuntimeError("PyMuPDF not installed")

    doc = fitz.open(pdf_path)
    pages_data = []
    for i, page in enumerate(doc):
        pages_data.append((i + 1, page.get_text("text")))
    doc.close()

    full_text = "\n".join(t for _, t in pages_data)

    # Build page offset map
    page_offsets = []
    offset = 0
    for pg_num, text in pages_data:
        page_offsets.append((offset, pg_num))
        offset += len(text) + 1

    def find_page(off: int) -> int:
        for i in range(len(page_offsets) - 1, -1, -1):
            if off >= page_offsets[i][0]:
                return page_offsets[i][1]
        return 1

    # Pre-compile a single pattern that finds ALL section starts
    all_sec_pattern = re.compile(
        r'(?:^|\n)(\d{1,3}[A-Z]?)\.\s+[A-Za-z]',
        re.MULTILINE
    )
    all_matches = list(all_sec_pattern.finditer(full_text))
    # Build a map: sec_num_str -> list of match objects
    from collections import defaultdict
    sec_positions = defaultdict(list)
    for m in all_matches:
        sec_positions[m.group(1)].append(m)

    recovered = 0
    still_missing = []

    for sec_num in missing:
        key = str(sec_num)
        positions = sec_positions.get(key, [])

        found = False
        for m in positions:
            # Get text after the section number up to the next section boundary
            start = m.end()
            # Find next section boundary within 5000 chars
            next_m = None
            for other in all_matches:
                if other.start() > m.start() and other.start() < m.start() + 5000:
                    next_m = other
                    break

            end = next_m.start() if next_m else min(m.start() + 4000, len(full_text))
            region = full_text[m.start():end]

            # Try to extract heading and body
            # Pattern: "N. heading[.—]body" or "N. HEADING\nbody"
            patterns = [
                re.compile(
                    r'^\d+\.\s+([A-Za-z][^\n.—\u2014\u0097]{3,250}?)'
                    r'[.—\u2014\u0097\-–][\-–]?\s*(.{25,})',
                    re.DOTALL
                ),
                re.compile(
                    r'^\d+\.\s+([A-Z][A-Z ,\(\)\[\]\-\.\/]{3,200}?)'
                    r'\d{0,4}\s*\n(.{25,})',
                    re.DOTALL
                ),
                re.compile(
                    r'^\d+\.\s+([^\n]{5,250})\n(.{30,})',
                    re.DOTALL
                ),
            ]

            for pat in patterns:
                pm = pat.match(region)
                if pm:
                    heading = pm.group(1).strip().rstrip(".")
                    body_text = region[pm.start(2):].strip()
                    # Clean
                    body_text = re.sub(r'^\d{1,3}\s*\n', '', body_text).strip()
                    body_text = re.sub(r'\n\d{1,3}\s+(Earlier|Section|CrPC)\s+.+$', '', body_text, flags=re.MULTILINE).strip()
                    if len(body_text) < 25:
                        continue

                    if not Section.objects.filter(act=act, section_number=key).exists():
                        Section.objects.create(
                            act=act,
                            section_number=key,
                            heading=heading,
                            statutory_text=body_text,
                            page_start=find_page(m.start()),
                            page_end=find_page(end),
                            source_url=act.source_url,
                            source_document_hash=act.document_hash,
                            dataset_version=act.dataset_version,
                            verification_status=VerificationStatus.EXTRACTED,
                        )
                        recovered += 1
                        print(f"  [RECOVERED] s.{sec_num}: {heading[:50]}")
                    found = True
                    break
            if found:
                break

        if not found:
            still_missing.append(sec_num)

    print(f"\n  Recovered: {recovered}")
    if still_missing:
        print(f"  Still missing: {still_missing}")

    total_now = Section.objects.filter(act=act).count()
    print(f"  Total in DB now: {total_now}/{EXPECTED[act_code]}")

    return {
        "act": act_code,
        "recovered": recovered,
        "still_missing": len(still_missing),
        "still_missing_nums": still_missing,
        "total_in_db": total_now,
    }


def main():
    parser = argparse.ArgumentParser(description="Recover missing sections from PDFs.")
    parser.add_argument("--act", default="", help="Act code: BNS, BNSS, or BSA.")
    parser.add_argument("--all", action="store_true", help="Recover all three acts.")
    args = parser.parse_args()

    results = []
    if args.all:
        for code in ["BNS", "BNSS", "BSA"]:
            results.append(recover_act(code))
    elif args.act:
        results.append(recover_act(args.act.upper()))
    else:
        parser.print_help()
        sys.exit(1)

    print(f"\n{'='*55}")
    print("  RECOVERY SUMMARY")
    print(f"{'='*55}")
    total_db = 0
    for r in results:
        total_db += r["total_in_db"]
        print(f"  {r['act']:5s}  recovered={r['recovered']:3d}  "
              f"still_missing={r['still_missing']:3d}  "
              f"in_db={r['total_in_db']:4d}/{EXPECTED[r['act']]:4d}")
    print(f"  {'TOTAL':5s}  in_db={total_db:4d}/1059")
    print(f"{'='*55}")
    print("\nNOTE: Recovered sections have status=EXTRACTED and require human review.")
    print("Sections still missing require manual extraction from the official PDF.")


if __name__ == "__main__":
    main()
