"""
scripts/repair_toc_sections.py
──────────────────────────────
Repair sections whose stored text came from the wrong place in the PDF:
the table of contents, a CrPC/BNSS comparison table, or a run-on that
swallowed the rest of the Act.

A section is a suspect if
  * its page is before the page where section 1 of the Act starts, or
  * its text is shorter than 60 characters or longer than 30,000, or
  * its text starts with another section's number and heading.

For each suspect the body is looked up again in the official PDF:
  * BNS and BSA: "N. Heading.—body" (scripts/recover_wrapped_headings.py)
  * BNSS (annotated PDF): "N. [old CrPC ref] HEADING IN CAPITALS" then body
A replacement is used only if it starts in the body of the Act, its end
was confirmed by the next section, and its length is plausible. Text is
copied from the PDF, then page numbers and running headers are removed.

Dry run by default. --apply backs up every changed section (text, heading,
pages, subsections, chunks) to data/backups/ first; --restore undoes it.

Usage
-----
    python scripts/repair_toc_sections.py
    python scripts/repair_toc_sections.py --apply
    python scripts/repair_toc_sections.py --restore data/backups/toc_repair_<stamp>.json
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

import django
django.setup()

from django.db import transaction

import recover_wrapped_headings as rw
from ai.extraction.page_artifacts import clean_page_artifacts
from apps.legal_sources.models import RetrievalChunk, Section, Subsection, VerificationStatus

MIN_CHARS, MAX_CHARS = 60, 30000


def _num(section_number):
    return int(re.match(r"\d+", section_number).group())


def _mostly_caps(text):
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 4 and sum(c.isupper() for c in letters) / len(letters) >= 0.8


_BNSS_START = r"(?m)^[ \t]*{n}\.[ \t]*(?:\[[^\]\n]*\][ \t]*)?(?P<head>[^\n]+)"

# Annotated BNSS PDF: each chapter ends with a CrPC-BNSS comparison table whose
# rows look like "58 Person arrested not to be detained", then a CHAPTER line.
_TABLE_LINE = re.compile(r"^\s*\d{1,3}[A-Z]?\s+[A-Z][a-z][^\n.]{2,}$")
_CHAPTER_LINE = re.compile(r"^\s*(?:CHAPTER\s+[IVXLC]+\b|Code OF CRIMINAL PROCEDURE\b)")
_EMBEDDED_SECTION = re.compile(r"(?m)^\s*\d{1,3}[A-Z]?\.\s*\[\d{1,3}[A-Z]?\s*CrPC\]")


def cut_tables(body):
    """Cut a BNSS section body at a chapter heading or a run of table rows."""
    lines = body.split("\n")
    for i, line in enumerate(lines):
        if _CHAPTER_LINE.match(line):
            return "\n".join(lines[:i]).rstrip()
        if (_TABLE_LINE.match(line) and i + 1 < len(lines) and _TABLE_LINE.match(lines[i + 1])):
            return "\n".join(lines[:i]).rstrip()
    return body


def has_table_text(text):
    lines = text.split("\n")
    return (sum(1 for l in lines if _TABLE_LINE.match(l)) >= 3
            or bool(_EMBEDDED_SECTION.search(text)))


def find_bnss_section(full_text, offsets, n):
    """Annotated BNSS layout: "N. [ref] HEADING IN CAPITALS<footnote>" then body."""
    for m in re.finditer(_BNSS_START.format(n=n), full_text):
        head = m.group("head").strip()
        if not _mostly_caps(head):
            continue  # comparison table or table of contents (mixed case)
        heading = re.sub(r"\s+", " ", re.sub(r"\d+\s*$", "", head)).strip(" .")
        body_start = m.end()
        nxt = None
        for cand in re.finditer(_BNSS_START.format(n=n + 1), full_text[body_start:]):
            if _mostly_caps(cand.group("head")):
                nxt = cand
                break
        if nxt:
            body_end, certain = body_start + nxt.start(), True
        else:
            body_end, certain = min(body_start + 3000, len(full_text)), False
        body = cut_tables(full_text[body_start:body_end].strip())
        if len(body) < 25:
            continue
        return {
            "section_number": str(n), "heading": heading, "statutory_text": body,
            "page_start": rw.page_at(offsets, m.start()),
            "page_end": rw.page_at(offsets, max(body_end - 1, m.start())),
            "boundary_found": certain,
        }
    return None


def body_start_page(act_code):
    s1 = Section.objects.filter(act__code=act_code, section_number="1").first()
    return s1.page_start if s1 and s1.page_start else 1


def is_suspect(s, body_page):
    t = s.statutory_text.strip()
    return ((s.page_start or 0) < body_page or len(t) < MIN_CHARS or len(t) > MAX_CHARS
            or bool(re.match(r"^\d{1,3}[A-Z]?\.\s+[A-Z]", t)) or has_table_text(t))


def plan(act_code):
    body_page = body_start_page(act_code)
    full, offsets = rw.build_text(rw.load_pages(str(PROJECT_ROOT / rw.PDF_FILES[act_code])))
    finder = find_bnss_section if act_code == "BNSS" else rw.find_section
    fixes, unresolved = [], []
    suspects = sorted((s for s in Section.objects.filter(act__code=act_code) if is_suspect(s, body_page)),
                      key=lambda s: _num(s.section_number))
    for s in suspects:
        rec = finder(full, offsets, _num(s.section_number))
        reason = None
        if rec is None:
            reason = "not found in the body of the PDF"
        elif rec["page_start"] < body_page:
            reason = f"only found before the body (page {rec['page_start']})"
        elif not rec["boundary_found"]:
            reason = "end of section not confirmed"
        else:
            rec["statutory_text"] = clean_page_artifacts(
                rec["statutory_text"], rec["page_start"], rec["page_end"]).strip()
            n = len(rec["statutory_text"])
            if not (MIN_CHARS <= n <= MAX_CHARS):
                reason = f"implausible length {n}"
        if reason:
            unresolved.append((s, reason))
        else:
            fixes.append((s, rec))
    return body_page, suspects, fixes, unresolved


def snapshot(s):
    return {
        "id": s.id, "heading": s.heading, "statutory_text": s.statutory_text,
        "page_start": s.page_start, "page_end": s.page_end, "indexed": s.indexed,
        "subsections": [{"subsection_number": x.subsection_number, "subsection_type": x.subsection_type,
                         "exact_text": x.exact_text, "order_index": x.order_index,
                         "source_page_start": x.source_page_start} for x in s.subsections.all()],
        "chunks": [{"chunk_index": c.chunk_index, "chunk_text": c.chunk_text, "act_code": c.act_code,
                    "section_number": c.section_number, "subsection_reference": c.subsection_reference,
                    "source_page_start": c.source_page_start, "source_page_end": c.source_page_end,
                    "dataset_version": c.dataset_version, "verification_status": c.verification_status}
                   for c in s.chunks.all()],
    }


def apply_fix(s, rec):
    from extract_act_structure import _extract_subsections, generate_chunks

    s.heading = rec["heading"] or s.heading
    s.statutory_text = rec["statutory_text"]
    s.page_start, s.page_end = rec["page_start"], rec["page_end"]
    s.verification_status = VerificationStatus.EXTRACTED
    s.save(update_fields=["heading", "statutory_text", "page_start", "page_end",
                          "verification_status", "updated_at"])
    s.subsections.all().delete()
    s.chunks.all().delete()
    subs = _extract_subsections(s.statutory_text, s.page_start)
    for x in subs:
        Subsection.objects.update_or_create(
            section=s, subsection_number=x["subsection_number"][:20],
            defaults={"subsection_type": x["subsection_type"], "exact_text": x["exact_text"],
                      "order_index": x["order_index"], "source_page_start": x.get("source_page_start")})
    rec_for_chunks = {"section_number": s.section_number, "heading": s.heading,
                      "statutory_text": s.statutory_text, "page_start": s.page_start,
                      "page_end": s.page_end, "subsections": subs}
    for c in generate_chunks([rec_for_chunks], s.act.code):
        RetrievalChunk.objects.create(
            section=s, chunk_index=c["chunk_index"], chunk_text=c["chunk_text"], act_code=s.act.code,
            section_number=s.section_number, subsection_reference=(c.get("subsection_reference") or "")[:20],
            source_page_start=c.get("source_page_start"), source_page_end=c.get("source_page_end"),
            dataset_version=s.dataset_version, verification_status=VerificationStatus.EXTRACTED)


def restore(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    with transaction.atomic():
        for row in data["sections"]:
            s = Section.objects.get(id=row["id"])
            s.heading, s.statutory_text = row["heading"], row["statutory_text"]
            s.page_start, s.page_end = row["page_start"], row["page_end"]
            s.save(update_fields=["heading", "statutory_text", "page_start", "page_end", "updated_at"])
            s.subsections.all().delete()
            s.chunks.all().delete()
            for x in row["subsections"]:
                Subsection.objects.create(section=s, **x)
            for c in row["chunks"]:
                RetrievalChunk.objects.create(section=s, **c)
    print(f"Restored {len(data['sections'])} sections from {path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--restore", metavar="BACKUP_JSON")
    args = ap.parse_args()
    if args.restore:
        restore(args.restore)
        return

    all_fixes, all_unresolved = [], []
    for act in ("BNS", "BNSS", "BSA"):
        body_page, suspects, fixes, unresolved = plan(act)
        print(f"\n=== {act}: body starts p{body_page} | suspects {len(suspects)} | "
              f"fixable {len(fixes)} | unresolved {len(unresolved)}")
        for s, rec in fixes:
            print(f"  fix  s.{s.section_number:>4} p{s.page_start}->{rec['page_start']}  "
                  f"{len(s.statutory_text):>6} -> {len(rec['statutory_text']):>5} chars | {rec['heading'][:55]}")
        for s, why in unresolved:
            print(f"  keep s.{s.section_number:>4} p{s.page_start} {len(s.statutory_text):>6} chars | {why}")
        all_fixes += fixes
        all_unresolved += unresolved

    print(f"\nTotal fixable {len(all_fixes)}, unresolved {len(all_unresolved)}")
    if not args.apply:
        print("(dry run; use --apply)")
        return

    backup_dir = PROJECT_ROOT / "data" / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f"toc_repair_{datetime.now():%Y%m%d_%H%M%S}.json"
    backup.write_text(json.dumps({"sections": [snapshot(s) for s, _ in all_fixes]},
                                 ensure_ascii=False), encoding="utf-8")
    print(f"Backup written: {backup}")
    with transaction.atomic():
        for s, rec in all_fixes:
            apply_fix(s, rec)
    print("Done. Rebuild the index: python manage.py build_legal_index --force")


if __name__ == "__main__":
    main()
