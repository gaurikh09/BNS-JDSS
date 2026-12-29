"""
scripts/extract_act_structure.py
──────────────────────────────────
Full extraction pipeline for BNS, BNSS, BSA official PDFs.

Extracts:
  - Act-level metadata
  - Chapters (Roman numeral headings)
  - Sections (with headings, statutory text, page references)
  - Subsections / clauses / provisos / explanations
  - Retrieval chunks

Never fabricates missing sections.
Never uses LLM to generate statutory text.
Marks uncertain boundaries for manual review.

Usage:
    python scripts/extract_act_structure.py --pdf pdfs/bns.pdf --act-code BNS
    python scripts/extract_act_structure.py --pdf pdfs/bnss.pdf --act-code BNSS
    python scripts/extract_act_structure.py --pdf pdfs/bsa.pdf --act-code BSA
    python scripts/extract_act_structure.py --all --pdf-dir pdfs/
"""

import argparse
import hashlib
import json
import logging
import os
import re
import sys
from pathlib import Path
from datetime import date

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

# ── Expected counts (validation targets only) ─────────────────────────
ACT_METADATA = {
    "BNS": {
        "full_name":    "Bharatiya Nyaya Sanhita",
        "year":         2023,
        "expected":     358,
        "source_url":   "https://www.indiacode.nic.in/handle/123456789/20062",
        "version":      "As passed — No. 45 of 2023",
        "commencement": "2024-07-01",
        "notification": "S.O. 2680(E), dated 23rd June 2024",
    },
    "BNSS": {
        "full_name":    "Bharatiya Nagarik Suraksha Sanhita",
        "year":         2023,
        "expected":     531,
        "source_url":   "https://www.indiacode.nic.in/handle/123456789/20063",
        "version":      "As passed — No. 46 of 2023",
        "commencement": "2024-07-01",
        "notification": "S.O. 2681(E), dated 23rd June 2024",
    },
    "BSA": {
        "full_name":    "Bharatiya Sakshya Adhiniyam",
        "year":         2023,
        "expected":     170,
        "source_url":   "https://www.indiacode.nic.in/handle/123456789/20064",
        "version":      "As passed — No. 47 of 2023",
        "commencement": "2024-07-01",
        "notification": "S.O. 2682(E), dated 23rd June 2024",
    },
}

# ── Regex patterns ────────────────────────────────────────────────────

# Section boundary: line starting with number(s) followed by period
# Handles: "1.", "303.", "115.", "Section 1.", "1A."  etc.
SECTION_RE = re.compile(
    r'^(?:Section\s+)?(\d{1,3}[A-Z]?)\.\s*(.+)?',
    re.MULTILINE | re.IGNORECASE
)

# Chapter heading: CHAPTER followed by Roman numerals or digits
CHAPTER_RE = re.compile(
    r'^\s*CHAPTER\s+((?:X{0,3})(?:IX|IV|V?I{0,3})|\d+)\s*$',
    re.MULTILINE | re.IGNORECASE
)

# Subsection: "(1)", "(2)" at start of line
SUBSECTION_RE = re.compile(r'^\s*\((\d+)\)\s(.+)', re.MULTILINE)

# Clause: "(a)", "(b)" at start of line
CLAUSE_RE = re.compile(r'^\s*\(([a-z])\)\s(.+)', re.MULTILINE)

# Proviso
PROVISO_RE = re.compile(r'^\s*Provided\s+(also\s+)?that\b', re.IGNORECASE | re.MULTILINE)

# Explanation
EXPLANATION_RE = re.compile(r'^\s*Explanation\s*[\d]*\.?\s*[—\-–]', re.IGNORECASE | re.MULTILINE)

# Exception
EXCEPTION_RE = re.compile(r'^\s*Exception\s*[\d]*\.?\s*[—\-–]', re.IGNORECASE | re.MULTILINE)


# ── SHA-256 ───────────────────────────────────────────────────────────

def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# ── Extract raw pages ─────────────────────────────────────────────────

def extract_pages(pdf_path: str) -> list:
    """Extract text from all pages using PyMuPDF."""
    try:
        import fitz
    except ImportError:
        raise RuntimeError("PyMuPDF not installed. Run: pip install PyMuPDF")

    doc = fitz.open(pdf_path)
    pages = []
    for i, page in enumerate(doc):
        text = page.get_text("text")
        pages.append({"page_number": i + 1, "text": text, "char_count": len(text)})
    doc.close()
    logger.info("Extracted %d pages from %s", len(pages), Path(pdf_path).name)
    return pages


# ── Detect chapters ────────────────────────────────────────────────────

def detect_chapters(pages: list) -> list:
    """Detect chapter boundaries from page text."""
    chapters = []
    current_chapter = None

    for pg in pages:
        lines = pg["text"].split("\n")
        for line in lines:
            m = CHAPTER_RE.match(line.strip())
            if m:
                # Find the heading on the next non-empty line
                heading = ""
                idx = lines.index(line)
                for nl in lines[idx + 1: idx + 4]:
                    nl = nl.strip()
                    if nl and not CHAPTER_RE.match(nl):
                        heading = nl
                        break

                if current_chapter:
                    chapters.append(current_chapter)

                current_chapter = {
                    "chapter_number": m.group(1).strip().upper(),
                    "chapter_heading": heading,
                    "start_page": pg["page_number"],
                    "end_page": pg["page_number"],
                    "source_pages": [pg["page_number"]],
                }
            elif current_chapter:
                current_chapter["end_page"] = pg["page_number"]
                if pg["page_number"] not in current_chapter["source_pages"]:
                    current_chapter["source_pages"].append(pg["page_number"])

    if current_chapter:
        chapters.append(current_chapter)

    logger.info("Detected %d chapters", len(chapters))
    return chapters


# ── Detect sections ────────────────────────────────────────────────────

def detect_sections(pages: list, act_code: str) -> list:
    """
    Detect sections from all three PDF formats.
    Uses a two-pass approach:
      Pass 1: extract boundaries from content pages
      Pass 2: for any section with empty body, search all pages for that section number
    """

    # ── Step 1: Skip TOC pages ─────────────────────────────────────────
    content_pages = []
    for pg in pages:
        lines = [ln.strip() for ln in pg["text"].split("\n") if ln.strip()]
        section_like = sum(1 for ln in lines if SECTION_RE.match(ln))
        avg_len = sum(len(ln) for ln in lines) / max(len(lines), 1)
        if section_like > 10 and avg_len < 100:
            continue
        content_pages.append(pg)

    logger.info("Content pages (non-TOC): %d / %d", len(content_pages), len(pages))
    if not content_pages:
        return []

    # ── Step 2: Join content pages ────────────────────────────────────
    full_text = ""
    page_offsets = []
    for pg in content_pages:
        page_offsets.append((len(full_text), pg["page_number"]))
        full_text += pg["text"] + "\n"

    def offset_to_page(offset: int) -> int:
        for i in range(len(page_offsets) - 1, -1, -1):
            if offset >= page_offsets[i][0]:
                return page_offsets[i][1]
        return content_pages[0]["page_number"]

    # ── Step 3: Detect PDF style ──────────────────────────────────────
    caps_count = sum(
        1 for ln in full_text.split("\n")
        if re.match(r'^\d{1,3}[A-Z]?\.\s+[A-Z][A-Z ]{4,}', ln.strip())
    )
    use_bnss_style = caps_count > 20
    logger.info("Detected style: %s (caps_count=%d)",
                "BNSS-ALL-CAPS" if use_bnss_style else "BNS-inline", caps_count)

    # ── Step 4: Extract boundaries ────────────────────────────────────
    if use_bnss_style:
        BNSS_RE = re.compile(
            r'(?:^|\n)'
            r'(\d{1,3}[A-Z]?)\.\s+'
            r'([A-Z][A-Z ,\(\)\[\]\-\./&\'\"]{3,300}?)'
            r'\d{0,4}\s*'
            r'(?=\n|\(|\Z)',
            re.MULTILINE
        )
        boundaries = _collect_boundaries(BNSS_RE, full_text, offset_to_page)
        logger.info("BNSS-style boundaries: %d", len(boundaries))
        if len(boundaries) < 50:
            INLINE_RE = _build_inline_re()
            extra = _collect_boundaries(INLINE_RE, full_text, offset_to_page)
            existing_nums = {b["sec_num"] for b in boundaries}
            for b in extra:
                if b["sec_num"] not in existing_nums:
                    boundaries.append(b)
            boundaries.sort(key=lambda b: b["offset"])
            logger.info("After supplement merge: %d boundaries", len(boundaries))
    else:
        INLINE_RE = _build_inline_re()
        boundaries = _collect_boundaries(INLINE_RE, full_text, offset_to_page)
        logger.info("Inline-style boundaries: %d", len(boundaries))

    if not boundaries:
        logger.warning("No boundaries found — falling back to line-by-line")
        return _fallback_section_detect(content_pages, act_code)

    # ── Step 5: Extract bodies ────────────────────────────────────────
    sections = []
    for i, b in enumerate(boundaries):
        start = b["start"]
        end = boundaries[i + 1]["offset"] if i + 1 < len(boundaries) else len(full_text)
        body = full_text[start:end].strip()

        # Clean artifacts
        body = re.sub(r'^\d{1,3}\s*\n', '', body).strip()
        body = re.sub(r'\n\d{1,3}\s+(Earlier|Section|CrPC|Crpc|IPC)\s+.+$', '', body, flags=re.MULTILINE).strip()
        body = re.sub(r'\nSection \d+ BNSS corresponds.+', '', body, flags=re.DOTALL).strip()

        is_uncertain = len(body) < 20
        reason = f"Very short body ({len(body)} chars)" if is_uncertain else ""

        if i > 0:
            prev_m = re.match(r'\d+', boundaries[i - 1]["sec_num"])
            cur_m  = re.match(r'\d+', b["sec_num"])
            if prev_m and cur_m:
                gap = int(cur_m.group()) - int(prev_m.group())
                if gap > 60 and int(cur_m.group()) > 100:
                    is_uncertain = True
                    reason += f" Gap {boundaries[i-1]['sec_num']}→{b['sec_num']}"

        subsections = _extract_subsections(body, b["page_num"])
        sections.append({
            "section_number":    b["sec_num"],
            "heading":           b["heading"],
            "statutory_text":    body,
            "page_start":        b["page_num"],
            "page_end":          offset_to_page(max(0, end - 1)),
            "subsections":       subsections,
            "is_uncertain":      is_uncertain,
            "uncertainty_reason": reason.strip(),
        })

    # ── Step 6: Second pass — fill empty-body sections ────────────────
    # For any section extracted with empty body, search ALL pages (including
    # ones we filtered as TOC) for that section number with body text.
    all_pages_text = ""
    all_page_offsets = []
    for pg in pages:
        all_page_offsets.append((len(all_pages_text), pg["page_number"]))
        all_pages_text += pg["text"] + "\n"

    def all_offset_to_page(offset: int) -> int:
        for i in range(len(all_page_offsets) - 1, -1, -1):
            if offset >= all_page_offsets[i][0]:
                return all_page_offsets[i][1]
        return pages[0]["page_number"]

    filled = 0
    for sec in sections:
        if sec["statutory_text"].strip():
            continue  # already has body text

        sec_num = sec["section_number"]
        # Search for this section with a longer body in ALL pages
        # Pattern: "N. heading.—body" where body has at least 30 chars
        full_search = re.compile(
            r'(?:^|\n)'
            + re.escape(sec_num) + r'\.'
            + r'\s*([A-Za-z][^\n]{3,300}?)'
            + r'[.—\-–\u2014\u0097][\-–\u2014]?\s*'
            + r'(.{30,})',
            re.MULTILINE | re.DOTALL
        )
        m2 = full_search.search(all_pages_text)
        if m2:
            # Find end of this section (next section boundary)
            next_sec = re.search(
                r'\n\d{1,3}[A-Z]?\.\s+[A-Za-z]',
                all_pages_text[m2.end():m2.end() + 3000]
            )
            body_end = m2.end() + (next_sec.start() if next_sec else 2000)
            body = all_pages_text[m2.end() - len(m2.group(2)):body_end].strip()
            body = re.sub(r'\n\d{1,3}\s*\n', '\n', body).strip()
            if len(body) >= 30:
                sec["statutory_text"] = body
                sec["heading"] = m2.group(1).strip().rstrip(".")
                sec["page_start"] = all_offset_to_page(m2.start())
                sec["is_uncertain"] = False
                sec["uncertainty_reason"] = ""
                filled += 1

    if filled:
        logger.info("Second pass filled %d empty sections in %s", filled, act_code)

    # ── Step 7: Deduplicate ───────────────────────────────────────────
    seen = {}
    deduped = []
    for s in sections:
        if s["section_number"] not in seen:
            seen[s["section_number"]] = True
            deduped.append(s)

    logger.info("Extracted %d unique sections from %s", len(deduped), act_code)
    return deduped


def _build_inline_re():
    return re.compile(
        r'(?:^|\n)'
        r'(\d{1,3}[A-Z]?)\.'
        r'\s*'
        r'([A-Za-z][^\n.—\u2014\u0097]{3,250}?)'
        r'[.—\-–\u2014\u2013\u0097\t]'
        r'[\-–\u2014]?'
        r'\s*',
        re.MULTILINE
    )


def _collect_boundaries(pattern, full_text: str, offset_to_page) -> list:
    boundaries = []
    for m in pattern.finditer(full_text):
        sec_num = m.group(1).strip()
        heading = m.group(2).strip().rstrip(".")
        try:
            base = int(re.match(r'\d+', sec_num).group())
            if not 1 <= base <= 600:
                continue
        except (AttributeError, ValueError):
            continue
        boundaries.append({
            "start":    m.end(),
            "sec_num":  sec_num,
            "heading":  heading,
            "offset":   m.start(),
            "page_num": offset_to_page(m.start()),
        })
    return boundaries



    # ── Step 1: Skip TOC pages ─────────────────────────────────────────
    content_pages = []
    for pg in pages:
        lines = [ln.strip() for ln in pg["text"].split("\n") if ln.strip()]
        section_like = sum(1 for ln in lines if SECTION_RE.match(ln))
        avg_len = sum(len(ln) for ln in lines) / max(len(lines), 1)
        # TOC: many short section-number lines, low average length
        if section_like > 10 and avg_len < 100:
            continue
        content_pages.append(pg)

    logger.info("Content pages (non-TOC): %d / %d", len(content_pages), len(pages))
    if not content_pages:
        return []

    # ── Step 2: Join pages into one text stream ────────────────────────
    full_text = ""
    page_offsets = []
    for pg in content_pages:
        page_offsets.append((len(full_text), pg["page_number"]))
        full_text += pg["text"] + "\n"

    def offset_to_page(offset: int) -> int:
        for i in range(len(page_offsets) - 1, -1, -1):
            if offset >= page_offsets[i][0]:
                return page_offsets[i][1]
        return content_pages[0]["page_number"]

    # ── Step 3: Detect PDF style ───────────────────────────────────────
    # Count ALL-CAPS section lines to choose parsing strategy
    caps_count = sum(
        1 for ln in full_text.split("\n")
        if re.match(r'^\d{1,3}[A-Z]?\.\s+[A-Z][A-Z ]{4,}', ln.strip())
    )
    use_bnss_style = caps_count > 20
    logger.info("Detected style: %s (caps_count=%d)", "BNSS-ALL-CAPS" if use_bnss_style else "BNS-inline", caps_count)

    # ── Step 4: Extract boundaries ────────────────────────────────────

    if use_bnss_style:
        # BNSS: "35. WHEN POLICE MAY ARREST WITHOUT WARRANT.36"
        # Heading ends at period or newline, trailing digits are footnote numbers
        BNSS_RE = re.compile(
            r'(?:^|\n)'
            r'(\d{1,3}[A-Z]?)\.\s+'          # section number + period + space
            r'([A-Z][A-Z ,\(\)\[\]\-\./&\'\"]{3,300}?)'  # ALL-CAPS heading
            r'\d{0,4}\s*'                     # optional trailing footnote number
            r'(?=\n|\(|\Z)',                   # followed by newline, subsection, or end
            re.MULTILINE
        )
        boundaries = _collect_boundaries(BNSS_RE, full_text, offset_to_page)
        logger.info("BNSS-style boundaries: %d", len(boundaries))

        # If too few, also try the inline dash pattern as supplement
        if len(boundaries) < 50:
            INLINE_RE = _build_inline_re()
            extra = _collect_boundaries(INLINE_RE, full_text, offset_to_page)
            # Merge, keeping BNSS ones for duplicates
            existing_nums = {b["sec_num"] for b in boundaries}
            for b in extra:
                if b["sec_num"] not in existing_nums:
                    boundaries.append(b)
            boundaries.sort(key=lambda b: b["offset"])
            logger.info("After supplement merge: %d boundaries", len(boundaries))
    else:
        # BNS/BSA: "18. Accident in doing a lawful act.—body"
        INLINE_RE = _build_inline_re()
        boundaries = _collect_boundaries(INLINE_RE, full_text, offset_to_page)
        logger.info("Inline-style boundaries: %d", len(boundaries))

    if not boundaries:
        logger.warning("No boundaries found — falling back to line-by-line")
        return _fallback_section_detect(content_pages, act_code)

    # ── Step 5: Extract section bodies ────────────────────────────────
    sections = []
    for i, b in enumerate(boundaries):
        start = b["start"]
        end = boundaries[i + 1]["offset"] if i + 1 < len(boundaries) else len(full_text)
        body = full_text[start:end].strip()

        # Clean up: remove leading page-number artifact (e.g. "23\n" at page top)
        body = re.sub(r'^\d{1,3}\s*\n', '', body).strip()
        # Remove trailing reference footnotes (lines like "35 Earlier Section...")
        body = re.sub(r'\n\d{1,3}\s+(Earlier|Section|CrPC|Crpc|IPC)\s+.+$', '', body, flags=re.MULTILINE).strip()
        # Remove the BNSS comparative reference section blocks
        body = re.sub(r'\nSection \d+ BNSS corresponds.+', '', body, flags=re.DOTALL).strip()

        is_uncertain = len(body) < 20
        reason = f"Very short body ({len(body)} chars)" if is_uncertain else ""

        if i > 0:
            prev_m = re.match(r'\d+', boundaries[i - 1]["sec_num"])
            cur_m  = re.match(r'\d+', b["sec_num"])
            if prev_m and cur_m:
                gap = int(cur_m.group()) - int(prev_m.group())
                if gap > 60 and int(cur_m.group()) > 100:
                    is_uncertain = True
                    reason += f" Gap {boundaries[i-1]['sec_num']}→{b['sec_num']}"

        subsections = _extract_subsections(body, b["page_num"])

        sections.append({
            "section_number":    b["sec_num"],
            "heading":           b["heading"],
            "statutory_text":    body,
            "page_start":        b["page_num"],
            "page_end":          offset_to_page(max(0, end - 1)),
            "subsections":       subsections,
            "is_uncertain":      is_uncertain,
            "uncertainty_reason": reason.strip(),
        })

    # ── Step 6: Deduplicate ────────────────────────────────────────────
    seen = {}
    deduped = []
    dups = 0
    for s in sections:
        if s["section_number"] not in seen:
            seen[s["section_number"]] = True
            deduped.append(s)
        else:
            dups += 1

    if dups:
        logger.info("Removed %d duplicate section numbers", dups)

    logger.info("Extracted %d unique sections from %s", len(deduped), act_code)
    return deduped


def _build_inline_re():
    """Build the BNS/BSA inline section regex."""
    return re.compile(
        r'(?:^|\n)'
        r'(\d{1,3}[A-Z]?)\.'
        r'\s*'
        r'([A-Za-z][^\n.—\u2014\u0097]{3,250}?)'
        r'[.—\-–\u2014\u2013\u0097\t]'
        r'[\-–\u2014]?'
        r'\s*',
        re.MULTILINE
    )


def _collect_boundaries(pattern, full_text: str, offset_to_page) -> list:
    """Collect section boundary dicts from a compiled regex match."""
    boundaries = []
    for m in pattern.finditer(full_text):
        sec_num = m.group(1).strip()
        heading = m.group(2).strip().rstrip(".")
        try:
            base = int(re.match(r'\d+', sec_num).group())
            if not 1 <= base <= 600:
                continue
        except (AttributeError, ValueError):
            continue
        boundaries.append({
            "start":    m.end(),
            "sec_num":  sec_num,
            "heading":  heading,
            "offset":   m.start(),
            "page_num": offset_to_page(m.start()),
        })
    return boundaries

    logger.info("Extracted %d unique sections from %s", len(deduped), act_code)
    return deduped


def _fallback_section_detect(content_pages: list, act_code: str) -> list:
    """Fallback: simple line-by-line section detection (original approach)."""
    all_lines = []
    for pg in content_pages:
        for ln in pg["text"].split("\n"):
            all_lines.append((pg["page_number"], ln))

    boundaries = []
    for idx, (page_num, line) in enumerate(all_lines):
        stripped = line.strip()
        m = SECTION_RE.match(stripped)
        if m:
            sec_num = m.group(1).strip()
            heading = (m.group(2) or "").strip()
            try:
                base = int(re.match(r'\d+', sec_num).group())
                if not 1 <= base <= 600:
                    continue
            except (AttributeError, ValueError):
                continue
            boundaries.append({"idx": idx, "page_num": page_num,
                                "sec_num": sec_num, "heading": heading})

    sections = []
    for i, b in enumerate(boundaries):
        end_idx = boundaries[i + 1]["idx"] if i + 1 < len(boundaries) else len(all_lines)
        body_lines = [all_lines[j][1] for j in range(b["idx"], end_idx)]
        body = "\n".join(ln for ln in body_lines[1:] if ln.strip()).strip()
        sections.append({
            "section_number": b["sec_num"],
            "heading": b["heading"],
            "statutory_text": body,
            "page_start": b["page_num"],
            "page_end": all_lines[end_idx - 1][0] if end_idx <= len(all_lines) else b["page_num"],
            "subsections": _extract_subsections(body, b["page_num"]),
            "is_uncertain": len(body) < 15,
            "uncertainty_reason": "",
        })

    seen = {}
    deduped = [s for s in sections if s["section_number"] not in seen and not seen.update({s["section_number"]: True})]
    return deduped


def _extract_subsections(text: str, base_page: int) -> list:
    """Extract subsections/clauses/provisos/explanations from section body."""
    subs = []
    order = 0
    for m in SUBSECTION_RE.finditer(text):
        subs.append({
            "subsection_number": f"({m.group(1)})",
            "subsection_type": "SUBSECTION",
            "exact_text": m.group(2).strip(),
            "order_index": order,
            "source_page_start": base_page,
        })
        order += 1

    for m in CLAUSE_RE.finditer(text):
        subs.append({
            "subsection_number": f"({m.group(1)})",
            "subsection_type": "CLAUSE",
            "exact_text": m.group(2).strip(),
            "order_index": order,
            "source_page_start": base_page,
        })
        order += 1

    for m in PROVISO_RE.finditer(text):
        start = m.start()
        end = text.find("\n", start + 10)
        if end == -1:
            end = start + 300
        subs.append({
            "subsection_number": "Proviso",
            "subsection_type": "PROVISO",
            "exact_text": text[start:end].strip(),
            "order_index": order,
            "source_page_start": base_page,
        })
        order += 1

    for m in EXPLANATION_RE.finditer(text):
        start = m.start()
        end = text.find("\n", start + 10)
        if end == -1:
            end = start + 300
        subs.append({
            "subsection_number": "Explanation",
            "subsection_type": "EXPLANATION",
            "exact_text": text[start:end].strip(),
            "order_index": order,
            "source_page_start": base_page,
        })
        order += 1

    return subs


# ── Generate retrieval chunks ─────────────────────────────────────────

def generate_chunks(sections: list, act_code: str, max_chars: int = 800) -> list:
    """
    Generate retrieval chunks from sections.
    Splits at subsection boundaries for long sections.
    Never changes statutory wording.
    """
    chunks = []
    for sec in sections:
        text = sec["statutory_text"]
        sec_num = sec["section_number"]
        heading = sec["heading"]

        # Short section — one chunk
        if len(text) <= max_chars:
            chunks.append({
                "section_number": sec_num,
                "chunk_index": 0,
                "chunk_text": f"Section {sec_num}" + (f": {heading}" if heading else "") + f"\n{text}",
                "subsection_reference": "",
                "source_page_start": sec.get("page_start"),
                "source_page_end": sec.get("page_end"),
            })
        else:
            # Split at subsection boundaries if available
            subs = sec.get("subsections", [])
            if subs:
                for ci, sub in enumerate(subs):
                    chunks.append({
                        "section_number": sec_num,
                        "chunk_index": ci,
                        "chunk_text": (
                            f"Section {sec_num}" + (f": {heading}" if heading else "") +
                            f" {sub['subsection_number']}\n{sub['exact_text']}"
                        ),
                        "subsection_reference": sub["subsection_number"],
                        "source_page_start": sub.get("source_page_start", sec.get("page_start")),
                        "source_page_end": sec.get("page_end"),
                    })
            else:
                # Split at paragraph boundaries
                paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
                ci = 0
                buf = f"Section {sec_num}" + (f": {heading}" if heading else "") + "\n"
                for para in paragraphs:
                    if len(buf) + len(para) > max_chars and buf:
                        chunks.append({
                            "section_number": sec_num,
                            "chunk_index": ci,
                            "chunk_text": buf.strip(),
                            "subsection_reference": "",
                            "source_page_start": sec.get("page_start"),
                            "source_page_end": sec.get("page_end"),
                        })
                        ci += 1
                        buf = f"Section {sec_num} (continued)\n{para}"
                    else:
                        buf += "\n" + para
                if buf.strip():
                    chunks.append({
                        "section_number": sec_num,
                        "chunk_index": ci,
                        "chunk_text": buf.strip(),
                        "subsection_reference": "",
                        "source_page_start": sec.get("page_start"),
                        "source_page_end": sec.get("page_end"),
                    })

    logger.info("Generated %d chunks for %s", len(chunks), act_code)
    return chunks


# ── Save to DB ────────────────────────────────────────────────────────

def save_to_db(act_code: str, pdf_path: str, doc_hash: str,
               chapters: list, sections: list, chunks: list,
               dataset_version: str = "1.0.0"):
    """Upsert all extracted records into the Django DB."""
    import django
    django.setup()

    from apps.legal_sources.models import (
        Act, Chapter, Section, Subsection,
        RetrievalChunk, DatasetVersion, VerificationStatus,
        EXPECTED_SECTION_COUNTS,
    )
    from django.db import transaction

    meta = ACT_METADATA[act_code]

    # Act
    act, _ = Act.objects.update_or_create(
        code=act_code,
        defaults={
            "full_name":             meta["full_name"],
            "year":                  meta["year"],
            "expected_section_count":meta["expected"],
            "source_url":            meta["source_url"],
            "source_document_name":  Path(pdf_path).name,
            "document_hash":         doc_hash,
            "document_version":      meta["version"],
            "commencement_date":     meta["commencement"],
            "commencement_notification": meta["notification"],
            "access_date":           date.today(),
            "dataset_version":       dataset_version,
        },
    )
    logger.info("Act upserted: %s", act)

    # Chapters
    chapter_map = {}
    for ch in chapters:
        obj, _ = Chapter.objects.update_or_create(
            act=act,
            chapter_number=ch["chapter_number"],
            defaults={
                "chapter_heading":  ch["chapter_heading"],
                "source_pages":     ch.get("source_pages", []),
                "verification_status": VerificationStatus.PENDING_REVIEW,
            },
        )
        chapter_map[ch["chapter_number"]] = obj
    logger.info("Upserted %d chapters", len(chapter_map))

    # Sections + Subsections
    created = updated = skipped = 0
    with transaction.atomic():
        for sec in sections:
            text = sec["statutory_text"].strip()
            if not text:
                logger.warning("Skipping %s s.%s — empty text (NOT fabricating)",
                               act_code, sec["section_number"])
                skipped += 1
                continue

            vstatus = (VerificationStatus.UNVERIFIED if sec.get("is_uncertain")
                       else VerificationStatus.EXTRACTED)

            section_obj, was_created = Section.objects.update_or_create(
                act=act,
                section_number=sec["section_number"],
                defaults={
                    "heading":               sec["heading"],
                    "statutory_text":        text,
                    "page_start":            sec.get("page_start"),
                    "page_end":              sec.get("page_end"),
                    "source_url":            meta["source_url"],
                    "source_document_hash":  doc_hash,
                    "dataset_version":       dataset_version,
                    "verification_status":   vstatus,
                },
            )
            if was_created:
                created += 1
            else:
                updated += 1

            # Subsections
            for sub in sec.get("subsections", []):
                sub_text = sub.get("exact_text", "").strip()
                if not sub_text:
                    continue
                Subsection.objects.update_or_create(
                    section=section_obj,
                    subsection_number=sub["subsection_number"],
                    defaults={
                        "subsection_type":  sub.get("subsection_type", "SUBSECTION"),
                        "exact_text":       sub_text,
                        "order_index":      sub.get("order_index", 0),
                        "source_page_start":sub.get("source_page_start"),
                    },
                )

    logger.info("Sections — created: %d  updated: %d  skipped: %d", created, updated, skipped)

    # Chunks
    chunk_created = chunk_updated = 0
    with transaction.atomic():
        for ch in chunks:
            try:
                section_obj = Section.objects.get(act=act, section_number=ch["section_number"])
            except Section.DoesNotExist:
                continue
            obj, was_created = RetrievalChunk.objects.update_or_create(
                section=section_obj,
                chunk_index=ch["chunk_index"],
                defaults={
                    "chunk_text":           ch["chunk_text"],
                    "act_code":             act_code,
                    "section_number":       ch["section_number"],
                    "subsection_reference": ch.get("subsection_reference", ""),
                    "source_page_start":    ch.get("source_page_start"),
                    "source_page_end":      ch.get("source_page_end"),
                    "dataset_version":      dataset_version,
                    "verification_status":  VerificationStatus.EXTRACTED,
                },
            )
            if was_created:
                chunk_created += 1
            else:
                chunk_updated += 1

    logger.info("Chunks — created: %d  updated: %d", chunk_created, chunk_updated)

    # Dataset version record
    DatasetVersion.objects.update_or_create(
        act=act,
        version_number=dataset_version,
        defaults={
            "source_document_name": Path(pdf_path).name,
            "source_document_hash": doc_hash,
            "source_url":           meta["source_url"],
            "expected_sections":    meta["expected"],
            "extracted_sections":   act.extracted_section_count(),
            "validation_status":    VerificationStatus.PENDING_REVIEW,
        },
    )

    return {
        "act":            act_code,
        "sections_created": created,
        "sections_updated": updated,
        "sections_skipped": skipped,
        "total_in_db":    act.extracted_section_count(),
        "expected":       meta["expected"],
        "gap":            act.completeness_gap(),
        "chunks":         chunk_created + chunk_updated,
    }


# ── Save JSONL files ──────────────────────────────────────────────────

def save_jsonl(act_code: str, sections: list, chunks: list, chapters: list):
    """Save structured JSONL and JSON outputs to data/processed/<act>/."""
    out_dir = PROJECT_ROOT / "data" / "processed" / act_code.lower()
    out_dir.mkdir(parents=True, exist_ok=True)

    # sections.jsonl
    with open(out_dir / "sections.jsonl", "w", encoding="utf-8") as f:
        for sec in sections:
            f.write(json.dumps({
                "record_id":      f"{act_code}_SEC_{sec['section_number']}",
                "act_code":       act_code,
                "section_number": sec["section_number"],
                "section_heading": sec["heading"],
                "exact_text":     sec["statutory_text"],
                "page_start":     sec.get("page_start"),
                "page_end":       sec.get("page_end"),
                "extraction_status": "UNCERTAIN" if sec.get("is_uncertain") else "EXTRACTED",
                "uncertainty_reason": sec.get("uncertainty_reason", ""),
                "subsection_count": len(sec.get("subsections", [])),
            }, ensure_ascii=False) + "\n")

    # subsections.jsonl
    with open(out_dir / "subsections.jsonl", "w", encoding="utf-8") as f:
        for sec in sections:
            for sub in sec.get("subsections", []):
                f.write(json.dumps({
                    "subsection_id":   f"{act_code}_SEC_{sec['section_number']}_SUB_{sub['subsection_number']}",
                    "parent_section":  sec["section_number"],
                    "subsection_number": sub["subsection_number"],
                    "subsection_type": sub.get("subsection_type", "SUBSECTION"),
                    "exact_text":      sub["exact_text"],
                }, ensure_ascii=False) + "\n")

    # chunks.jsonl
    with open(out_dir / "chunks.jsonl", "w", encoding="utf-8") as f:
        for ch in chunks:
            f.write(json.dumps({
                "chunk_id":         f"{act_code}_CHUNK_{ch['section_number']}_{ch['chunk_index']}",
                "act_code":         act_code,
                "section_number":   ch["section_number"],
                "chunk_index":      ch["chunk_index"],
                "chunk_text":       ch["chunk_text"],
                "subsection_reference": ch.get("subsection_reference", ""),
                "source_page_start": ch.get("source_page_start"),
            }, ensure_ascii=False) + "\n")

    # chapters.json
    with open(out_dir / "chapters.json", "w", encoding="utf-8") as f:
        json.dump(chapters, f, ensure_ascii=False, indent=2)

    logger.info("JSONL files written to %s", out_dir)


# ── Main ──────────────────────────────────────────────────────────────

def process_one(act_code: str, pdf_path: str, dataset_version: str = "1.0.0") -> dict:
    print(f"\n{'='*60}")
    print(f"  Processing {act_code} — {Path(pdf_path).name}")
    print(f"{'='*60}")

    # Hash
    doc_hash = sha256_file(pdf_path)
    print(f"  SHA-256  : {doc_hash[:16]}...")
    print(f"  Expected : {ACT_METADATA[act_code]['expected']} sections")

    # Extract pages
    pages = extract_pages(pdf_path)
    total_chars = sum(p["char_count"] for p in pages)
    print(f"  Pages    : {len(pages)}")
    print(f"  Total chars: {total_chars:,}")

    if total_chars < 5000:
        print(f"  WARNING: Very little text extracted. The PDF may be scanned.")
        print(f"  Run with OCR enabled (USE_OCR=True) for scanned documents.")

    # Detect chapters
    chapters = detect_chapters(pages)
    print(f"  Chapters : {len(chapters)}")

    # Detect sections
    sections = detect_sections(pages, act_code)
    print(f"  Sections : {len(sections)} (expected {ACT_METADATA[act_code]['expected']})")
    uncertain = sum(1 for s in sections if s.get("is_uncertain"))
    print(f"  Uncertain: {uncertain}")

    # Chunks
    chunks = generate_chunks(sections, act_code)
    print(f"  Chunks   : {len(chunks)}")

    # Save JSONL
    save_jsonl(act_code, sections, chunks, chapters)

    # Save to DB
    result = save_to_db(act_code, pdf_path, doc_hash, chapters, sections, chunks, dataset_version)

    print(f"\n  DB result:")
    print(f"    Created : {result['sections_created']}")
    print(f"    Updated : {result['sections_updated']}")
    print(f"    Skipped : {result['sections_skipped']}")
    print(f"    In DB   : {result['total_in_db']}")
    print(f"    Expected: {result['expected']}")
    gap = result['gap']
    if gap > 0:
        print(f"    GAP     : {gap} sections missing — investigate against official PDF")
    elif gap < 0:
        print(f"    EXTRA   : {abs(gap)} more than expected — check for false positives")
    else:
        print(f"    COMPLETE: extracted == expected!")

    return result


def main():
    parser = argparse.ArgumentParser(description="Extract BNS/BNSS/BSA structure from official PDFs.")
    parser.add_argument("--pdf",      default="", help="Path to a single PDF file.")
    parser.add_argument("--act-code", default="", help="Act code: BNS, BNSS, or BSA.")
    parser.add_argument("--all",      action="store_true", help="Process all three acts.")
    parser.add_argument("--pdf-dir",  default="pdfs/", help="Directory containing bns.pdf, bnss.pdf, bsa.pdf.")
    parser.add_argument("--version",  default="1.0.0", help="Dataset version label.")
    args = parser.parse_args()

    import django
    django.setup()

    results = []
    if args.all:
        pdf_dir = PROJECT_ROOT / args.pdf_dir
        for act_code, filename in [("BNS","bns.pdf"), ("BNSS","bnss.pdf"), ("BSA","bsa.pdf")]:
            pdf_path = pdf_dir / filename
            if not pdf_path.exists():
                print(f"  SKIP: {pdf_path} not found")
                continue
            results.append(process_one(act_code, str(pdf_path), args.version))
    elif args.pdf and args.act_code:
        if not Path(args.pdf).exists():
            print(f"ERROR: {args.pdf} not found")
            sys.exit(1)
        results.append(process_one(args.act_code.upper(), args.pdf, args.version))
    else:
        parser.print_help()
        sys.exit(1)

    # Summary
    print(f"\n{'='*60}")
    print("  EXTRACTION SUMMARY")
    print(f"{'='*60}")
    total_extracted = 0
    for r in results:
        total_extracted += r["total_in_db"]
        status = "✓" if r["gap"] == 0 else f"GAP={r['gap']}"
        print(f"  {r['act']:5s}  in_db={r['total_in_db']:4d}  expected={r['expected']:4d}  {status}")
    print(f"  {'TOTAL':5s}  in_db={total_extracted:4d}  expected=1059")
    print(f"{'='*60}")
    print("\nNOTE: All extracted sections have status=EXTRACTED.")
    print("A human reviewer must verify each section against the official")
    print("published text before it is marked HUMAN_REVIEWED.")


if __name__ == "__main__":
    main()
