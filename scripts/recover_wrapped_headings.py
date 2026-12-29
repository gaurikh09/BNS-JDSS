"""
scripts/recover_wrapped_headings.py
───────────────────────────────────
Recover sections that the main extractor missed because the section heading
wraps onto a second line in the official PDF, for example:

    10. Punishment of person guilty of one of several offences, judgment stating that it is doubtful
    of which.—In all cases in which judgment is given ...

The text is copied from the official PDF. Nothing is generated or paraphrased.
A table-of-contents line is skipped because it has no ".—" after the heading.

Usage
-----
    python scripts/recover_wrapped_headings.py            # dry run, prints what it finds
    python scripts/recover_wrapped_headings.py --apply    # writes Section, Subsection, RetrievalChunk rows
    python scripts/recover_wrapped_headings.py --act BNS --apply
"""
import argparse
import os
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django
django.setup()

from django.db import transaction

from apps.legal_sources.models import (
    Act, RetrievalChunk, Section, Subsection, VerificationStatus,
)

EXPECTED = {"BNS": 358, "BNSS": 531, "BSA": 170}
PDF_FILES = {"BNS": "pdfs/bns.pdf", "BNSS": "pdfs/bnss.pdf", "BSA": "pdfs/bsa.pdf"}

# Heading ends at an em dash or en dash, usually preceded by a full stop
# (a few headings, such as BNS 217, have the dash without one).
HEADING_END = re.compile(r"\.?\s*[\u2014\u2013]")
PAGE_NUMBER_LINE = re.compile(r"^\s*\d{1,3}\s*$")


def load_pages(pdf_path):
    """Return a list of (page_number, text) with the bare page-number line removed."""
    import fitz

    pages = []
    with fitz.open(pdf_path) as doc:
        for i, page in enumerate(doc):
            lines = page.get_text("text").split("\n")
            if lines and PAGE_NUMBER_LINE.match(lines[0]):
                lines = lines[1:]
            pages.append((i + 1, "\n".join(lines)))
    return pages


def build_text(pages):
    """Join pages and remember where each page starts, for page lookups."""
    parts, offsets, pos = [], [], 0
    for number, text in pages:
        offsets.append((pos, number))
        parts.append(text)
        pos += len(text) + 1
    return "\n".join(parts), offsets


def page_at(offsets, pos):
    page = offsets[0][1]
    for start, number in offsets:
        if start <= pos:
            page = number
        else:
            break
    return page


def find_section(full_text, offsets, n):
    """
    Locate section n in the body of the Act. Returns a dict or None.
    """
    start_re = re.compile(r"(?m)^[ \t]*%d\.[ \t]+[A-Z]" % n)
    next_re = re.compile(r"(?m)^[ \t]*%d[A-Z]?\.[ \t]+[A-Z]" % (n + 1))

    for m in start_re.finditer(full_text):
        window = full_text[m.start(): m.start() + 600]
        end = HEADING_END.search(window)
        if not end:
            continue  # table-of-contents line: no ".—" after the heading
        head_raw = window[: end.start()]
        heading = re.sub(r"\s+", " ", re.sub(r"^\s*%d\.\s*" % n, "", head_raw)).strip()
        if not (3 <= len(heading) <= 400):
            continue

        body_start = m.start() + end.end()
        nxt = next_re.search(full_text, body_start)
        if nxt:
            body_end, certain = nxt.start(), True
        else:
            body_end, certain = min(body_start + 3000, len(full_text)), False
        body = full_text[body_start:body_end].strip()
        if len(body) < 25:
            continue
        return {
            "section_number": str(n),
            "heading": heading,
            "statutory_text": body,
            "page_start": page_at(offsets, m.start()),
            "page_end": page_at(offsets, max(body_end - 1, m.start())),
            "boundary_found": certain,
        }
    return None


def missing_numbers(act_code):
    have = set()
    for s in Section.objects.filter(act__code=act_code):
        m = re.match(r"^(\d+)", s.section_number)
        if m:
            have.add(int(m.group(1)))
    return [n for n in range(1, EXPECTED[act_code] + 1) if n not in have]


def save(act, rec, doc_hash, dataset_version):
    from extract_act_structure import _extract_subsections, generate_chunks

    section = Section.objects.create(
        act=act,
        section_number=rec["section_number"],
        heading=rec["heading"],
        statutory_text=rec["statutory_text"],
        page_start=rec["page_start"],
        page_end=rec["page_end"],
        source_url=act.source_url,
        source_document_hash=doc_hash,
        dataset_version=dataset_version,
        verification_status=VerificationStatus.EXTRACTED,
    )
    subs = _extract_subsections(rec["statutory_text"], rec["page_start"])
    for s in subs:
        # Same behaviour as extract_act_structure.save_to_db: a repeated
        # number inside one section overwrites the earlier entry.
        Subsection.objects.update_or_create(
            section=section,
            subsection_number=s["subsection_number"][:20],
            defaults={
                "subsection_type": s["subsection_type"],
                "exact_text": s["exact_text"],
                "order_index": s["order_index"],
                "source_page_start": s.get("source_page_start"),
            },
        )
    chunks = generate_chunks(
        [{**rec, "subsections": subs}], act.code,
    )
    for c in chunks:
        RetrievalChunk.objects.create(
            section=section,
            chunk_index=c["chunk_index"],
            chunk_text=c["chunk_text"],
            act_code=act.code,
            section_number=rec["section_number"],
            subsection_reference=(c.get("subsection_reference") or "")[:20],
            source_page_start=c.get("source_page_start"),
            source_page_end=c.get("source_page_end"),
            dataset_version=dataset_version,
            verification_status=VerificationStatus.EXTRACTED,
        )
    return len(subs), len(chunks)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--act", choices=list(EXPECTED), help="Only this Act (default: all)")
    ap.add_argument("--apply", action="store_true", help="Write to the database")
    args = ap.parse_args()

    for code in ([args.act] if args.act else list(EXPECTED)):
        missing = missing_numbers(code)
        print(f"\n=== {code}: {len(missing)} missing")
        if not missing:
            continue
        act = Act.objects.get(code=code)
        sample = Section.objects.filter(act=act).exclude(source_document_hash="").first()
        doc_hash = sample.source_document_hash if sample else ""
        dataset_version = sample.dataset_version if sample else "1.0.0"
        full_text, offsets = build_text(load_pages(str(PROJECT_ROOT / PDF_FILES[code])))

        found, not_found = [], []
        for n in missing:
            rec = find_section(full_text, offsets, n)
            (found if rec else not_found).append(rec or n)

        for r in found:
            flag = "" if r["boundary_found"] else "  [END NOT CONFIRMED]"
            print(f"  s.{r['section_number']:>3} p{r['page_start']}-{r['page_end']} "
                  f"{len(r['statutory_text']):>5} chars | {r['heading'][:62]}{flag}")
        if not_found:
            print(f"  NOT FOUND: {not_found}")

        if args.apply and found:
            with transaction.atomic():
                subs = chunks = 0
                for r in found:
                    s, c = save(act, r, doc_hash, dataset_version)
                    subs, chunks = subs + s, chunks + c
            print(f"  saved {len(found)} sections, {subs} subsections, {chunks} chunks")
        elif found:
            print("  (dry run: nothing written; use --apply)")


if __name__ == "__main__":
    main()
