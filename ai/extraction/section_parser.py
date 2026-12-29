"""
ai.extraction.section_parser
──────────────────────────────
Parse raw extracted text from an Indian statute PDF/DOCX into individual
section records with headings, subsections, and page references.

Design principles
-----------------
1. Never fabricate section text — if a boundary is uncertain, flag it
   for manual review rather than guessing.
2. Preserve the exact extracted text verbatim.
3. Record page numbers from the source extraction.
4. Different Acts (BNS, BNSS, BSA) may have slightly different section
   numbering formats — the parser uses a configurable pattern set.
5. The parser is pure Python (no Django dependency) so it can be tested
   independently.
6. Output is a list of ParsedSection dataclasses that map directly to
   the existing legal_sources.Section model fields.

Pattern strategy
----------------
Indian statutes typically number sections as:
  - "1." or "Section 1." at the start of a line
  - Sometimes followed by a heading on the same line or the next
  - Subsections: "(1)", "(2)", etc.
  - Clauses: "(a)", "(b)", etc.
  - Explanations: "Explanation 1.—", "Explanation.—"
  - Provisos: "Provided that", "Provided further that"
  - Exceptions: "Exception 1.—"

The parser looks for lines starting with a section number pattern
and treats everything until the next section boundary as the body text.
"""

import re
import logging
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

logger = logging.getLogger(__name__)


# ── Data classes ──────────────────────────────────────────────────────

@dataclass
class ParsedSection:
    """
    A single parsed section from a legal document.

    Fields map directly to the legal_sources.Section model:
      section_number  → Section.section_number
      heading         → Section.heading
      statutory_text  → Section.statutory_text
      page_start      → (metadata, not on Section but tracked)
      page_end        → (metadata, not on Section but tracked)
      subsections     → list of (identifier, text) tuples
      is_uncertain    → flag for manual review
      uncertainty_reason → why the boundary was flagged
    """
    section_number:      str = ""
    heading:             str = ""
    statutory_text:       str = ""
    page_start:          int = 0
    page_end:            int = 0
    subsections:         List[Tuple[str, str]] = field(default_factory=list)
    is_uncertain:        bool = False
    uncertainty_reason:  str = ""


@dataclass
class ParseResult:
    """Result of parsing a full document."""
    sections:             List[ParsedSection] = field(default_factory=list)
    unparsed_text:        str = ""
    errors:               List[str] = field(default_factory=list)
    warnings:             List[str] = field(default_factory=list)
    total_pages:          int = 0
    parser_version:       str = "1.0.0"

    @property
    def section_count(self) -> int:
        return len(self.sections)

    @property
    def uncertain_count(self) -> int:
        return sum(1 for s in self.sections if s.is_uncertain)


# ── Section number patterns ───────────────────────────────────────────

# Primary pattern: line starts with a number followed by "."
# e.g. "1. Short title, commencement and application."
#      "303. Theft."
#      "Section 303."
#
# The number can be followed by:
#   - A period and space: "1. "
#   - Just a period: "1."
#   - A parenthetical: "115(2)."
#   - A letter: "2(1)(a)."
#
# We also handle the "Section N." prefix form.

_SECTION_NUM_PATTERN = re.compile(
    r'^\s*(?:Section\s+)?'           # Optional "Section " prefix
    r'(\d+(?:\(\d+\))?(?:\([a-z]\))?)'  # Section number: 1, 115, 115(2), 2(1)(a)
    r'\s*\.\s*'                        # Period separator (required)
    r'(.+)?',                           # Optional heading text on same line
    re.IGNORECASE | re.MULTILINE
)

# Alternative pattern for sections with no period after number
# e.g. "1 Short title" (some PDFs lose the period during extraction)
_SECTION_NUM_ALT = re.compile(
    r'^\s*(\d{1,4})\s+'               # Number followed by space
    r'([A-Z][^\d]{10,})',             # Capitalized heading (at least 10 chars)
)

# Subsection pattern: "(1)", "(2)" at start of line
_SUBSECTION_PATTERN = re.compile(
    r'^\s*\((\d+)\)\s*(.+)',
    re.MULTILINE
)

# Explanation pattern
_EXPLANATION_PATTERN = re.compile(
    r'^\s*Explanation\s*\d*\.?\s*[—\-–]\s*(.+)',
    re.IGNORECASE | re.MULTILINE
)

# Proviso pattern
_PROVISO_PATTERN = re.compile(
    r'^\s*Provided\s+(?:also\s+)?that\s+(.+)',
    re.IGNORECASE | re.MULTILINE
)

# Exception pattern
_EXCEPTION_PATTERN = re.compile(
    r'^\s*Exception\s*\d*\.?\s*[—\-–]\s*(.+)',
    re.IGNORECASE
)

# Schedule pattern
_SCHEDULE_PATTERN = re.compile(
    r'^\s*(?:THE\s+)?SCHEDULE\s*(?:FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|\d+)?',
    re.IGNORECASE
)

# Heading detection: a line that is mostly uppercase or title case
# and doesn't start with a section number
_HEADING_LIKE = re.compile(
    r'^[A-Z][A-Z\s,.\-–—()]+(?:\.|:)?$'
)


# ── Parser ────────────────────────────────────────────────────────────

def parse_legal_text(
    pages_text: List[str],
    act_code: str = "",
    min_section_text_length: int = 20,
) -> ParseResult:
    """
    Parse extracted text into individual sections.

    Parameters
    ----------
    pages_text : list[str]
        Text from each page, as produced by the extraction pipeline
        (e.g. ExtractionResult.pages[i].text).
    act_code : str
        Act code (BNS / BNSS / BSA) — used for logging only.
    min_section_text_length : int
        Minimum length of statutory text to be considered a valid section.
        Shorter sections are flagged as uncertain.

    Returns
    -------
    ParseResult  with sections, errors, warnings, and metadata.
    """
    result = ParseResult(total_pages=len(pages_text))

    if not pages_text:
        result.errors.append("No pages provided to parse.")
        return result

    # Join all page text, keeping page markers for page reference calculation
    page_marker = "\n[[PAGE_BREAK]]\n"
    full_text = page_marker.join(pages_text)
    page_starts = [0]  # character offset of each page
    for i, pt in enumerate(pages_text):
        if i < len(pages_text) - 1:
            page_starts.append(page_starts[-1] + len(pt) + len(page_marker))

    def char_offset_to_page(offset: int) -> int:
        """Convert a character offset to a 1-indexed page number."""
        for i in range(len(page_starts) - 1, -1, -1):
            if offset >= page_starts[i]:
                return i + 1
        return 1

    # Search for section boundaries in the full text (with page markers)
    # Page markers won't match any section pattern, so they're safe to keep
    lines = full_text.split("\n")
    section_starts: List[Tuple[int, str, str, int]] = []  # (line_idx, section_num, heading, char_offset)

    char_offset = 0
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            char_offset += len(line) + 1  # +1 for newline
            continue

        # Try primary pattern
        match = _SECTION_NUM_PATTERN.match(stripped)
        if match:
            sec_num = match.group(1)
            heading = (match.group(2) or "").strip()
            # Validate: section number should be reasonable (1-999, with optional subsections)
            base_num = re.match(r'\d+', sec_num)
            if base_num and 1 <= int(base_num.group()) <= 999:
                section_starts.append((idx, sec_num, heading, char_offset))

        char_offset += len(line) + 1

    # If no sections found with primary pattern, try alternative
    if not section_starts:
        result.warnings.append(
            "Primary section pattern found no matches. Trying alternative pattern."
        )
        char_offset = 0
        for idx, line in enumerate(lines):
            stripped = line.strip()
            match = _SECTION_NUM_ALT.match(stripped)
            if match:
                sec_num = match.group(1)
                heading = match.group(2).strip().rstrip(".")
                section_starts.append((idx, sec_num, heading, char_offset))
            char_offset += len(line) + 1

    if not section_starts:
        result.errors.append(
            "No section boundaries detected. The document may use a non-standard "
            "numbering format or may require manual section identification."
        )
        result.unparsed_text = full_text[:5000].replace(page_marker, "\n")
        return result

    # Extract section bodies
    for i, (line_idx, sec_num, heading, start_offset) in enumerate(section_starts):
        # Body starts at this line, ends at the next section boundary
        if i + 1 < len(section_starts):
            next_line_idx = section_starts[i + 1][0]
        else:
            next_line_idx = len(lines)

        # Collect body lines (everything from the section start line to the next)
        body_lines = lines[line_idx:next_line_idx]

        # The first line contains the section number + possibly the heading
        # Extract the heading properly: if the heading is on the same line as
        # the number, use it; otherwise check the next non-empty line
        if not heading and len(body_lines) > 1:
            for nl in body_lines[1:5]:
                nl_stripped = nl.strip()
                if nl_stripped and not _SECTION_NUM_PATTERN.match(nl_stripped):
                    if _HEADING_LIKE.match(nl_stripped) or len(nl_stripped) < 200:
                        heading = nl_stripped.rstrip(".")
                        break

        # Build the statutory text from body lines
        # Remove the section number from the first line
        first_line = body_lines[0]
        first_match = _SECTION_NUM_PATTERN.match(first_line.strip())
        if first_match:
            # Keep only the text after the section number and heading
            if first_match.group(2):
                # Heading was on the same line — text after heading is body
                text_after_num = first_line.strip()[first_match.end():].strip()
            else:
                text_after_num = ""
        else:
            text_after_num = first_line

        body_text_parts = [text_after_num] if text_after_num else []
        body_text_parts.extend(body_lines[1:])
        # Filter out page markers from body text
        statutory_text = "\n".join(
            p for p in body_text_parts
            if p.strip() and "[[PAGE_BREAK]]" not in p
        ).strip()

        # Clean up heading
        heading = heading.rstrip(".") if heading else ""

        # Calculate page range
        page_start = char_offset_to_page(start_offset)
        # End page: find the offset of the last line in this section
        end_offset = start_offset
        for bl in body_lines:
            end_offset += len(bl) + 1
        page_end = char_offset_to_page(end_offset)

        # Extract subsections from the body
        subsections = _extract_subsections(statutory_text)

        # Validate
        is_uncertain = False
        reason = ""
        if len(statutory_text) < min_section_text_length:
            is_uncertain = True
            reason = f"Section text is very short ({len(statutory_text)} chars) — may be incomplete."

        # Check for suspicious patterns
        if heading and len(heading) > 500:
            is_uncertain = True
            reason = (reason + " " if reason else "") + \
                     "Heading is unusually long — may include body text."

        # Check if section number looks like a false positive (e.g. a list item)
        base = re.match(r'(\d+)', sec_num)
        if base:
            num = int(base.group(1))
            # Check for large gaps in section numbering (might indicate false positives)
            if i > 0:
                prev_base = re.match(r'(\d+)', section_starts[i-1][1])
                if prev_base:
                    prev_num = int(prev_base.group(1))
                    gap = num - prev_num
                    if gap > 100 and num > 200:
                        is_uncertain = True
                        reason = (reason + " " if reason else "") + \
                                 f"Large numbering gap ({prev_num}→{num}) — possible false positive."

        result.sections.append(ParsedSection(
            section_number     = sec_num,
            heading            = heading,
            statutory_text     = statutory_text,
            page_start         = page_start,
            page_end           = page_end,
            subsections        = subsections,
            is_uncertain       = is_uncertain,
            uncertainty_reason = reason.strip(),
        ))

    # Check for text before the first section (preamble)
    if section_starts and section_starts[0][0] > 5:
        preamble_lines = lines[:section_starts[0][0]]
        preamble = "\n".join(l for l in preamble_lines if l.strip())
        if len(preamble) > 100:
            result.warnings.append(
                f"Preamble text detected ({len(preamble)} chars) before first section. "
                "This may contain the Act's title, enactment clause, or table of contents."
            )

    logger.info(
        "Parsed %s: %d sections, %d uncertain, %d errors, %d warnings",
        act_code or "document", result.section_count,
        result.uncertain_count, len(result.errors), len(result.warnings),
    )
    return result


def _extract_subsections(text: str) -> List[Tuple[str, str]]:
    """
    Extract subsection identifiers and their text from a section body.

    Returns
    -------
    list of (identifier, text) tuples, e.g. ("(1)", "Whoever commits theft...").
    """
    subsections = []
    for match in _SUBSECTION_PATTERN.finditer(text):
        identifier = f"({match.group(1)})"
        sub_text = match.group(2).strip()
        if sub_text:
            subsections.append((identifier, sub_text[:200]))  # cap for storage
    return subsections


# ── Utility: detect document structure ─────────────────────────────────

def detect_document_structure(pages_text: List[str]) -> dict:
    """
    Quick heuristic check of document structure without full parsing.
    Useful for pre-flight checks before running the full parser.

    Returns
    -------
    dict  {
        has_sections: bool,
        estimated_section_count: int,
        has_subsections: bool,
        has_explanations: bool,
        has_provisos: bool,
        has_schedules: bool,
        total_chars: int,
        total_pages: int,
    }
    """
    full_text = "\n".join(pages_text)

    section_matches = list(_SECTION_NUM_PATTERN.finditer(full_text))
    has_subsections = bool(_SUBSECTION_PATTERN.search(full_text))
    has_explanations = bool(_EXPLANATION_PATTERN.search(full_text))
    has_provisos = bool(_PROVISO_PATTERN.search(full_text))
    has_schedules = bool(_SCHEDULE_PATTERN.search(full_text))

    # De-duplicate section numbers (some may be repeated in headers/footers)
    seen_nums = set()
    unique_sections = 0
    for m in section_matches:
        base = re.match(r'\d+', m.group(1))
        if base:
            num = int(base.group())
            if num not in seen_nums and 1 <= num <= 999:
                seen_nums.add(num)
                unique_sections += 1

    return {
        "has_sections":            unique_sections > 0,
        "estimated_section_count": unique_sections,
        "has_subsections":         has_subsections,
        "has_explanations":        has_explanations,
        "has_provisos":            has_provisos,
        "has_schedules":           has_schedules,
        "total_chars":             len(full_text),
        "total_pages":             len(pages_text),
    }


# ── Utility: convert ParseResult to exportable records ─────────────────

def to_export_records(result: ParseResult, act_code: str, act_year: int,
                      source_url: str = "", source_hash: str = "",
                      source_version: str = "") -> List[dict]:
    """
    Convert a ParseResult into a list of dict records suitable for
    JSON export or direct upsert into the legal_sources.Section model.

    Each record has the fields specified in the dataset spec:
    record_id, act_name, act_year, section_number, section_heading,
    subsection_identifier, exact_text, page_start, page_end,
    source_url, source_document_hash, source_version,
    commencement_date, amendment_metadata, extraction_status,
    human_verification_status, created_at, updated_at
    """
    import hashlib
    import json

    records = []
    for i, sec in enumerate(result.sections, 1):
        record_id = f"{act_code}-{sec.section_number}-{hashlib.sha256(sec.statutory_text[:100].encode()).hexdigest()[:8]}"

        record = {
            "record_id":                  record_id,
            "act_code":                   act_code,
            "act_year":                   act_year,
            "section_number":             sec.section_number,
            "section_heading":            sec.heading,
            "subsection_identifier":      "",  # sections are top-level; subsections listed separately
            "exact_text":                 sec.statutory_text,
            "page_start":                 sec.page_start,
            "page_end":                   sec.page_end,
            "source_url":                 source_url,
            "source_document_hash":       source_hash,
            "source_version":             source_version,
            "commencement_date":          "",  # to be filled when verified
            "amendment_metadata":         {},  # to be filled when verified
            "extraction_status":          "UNCERTAIN" if sec.is_uncertain else "EXTRACTED",
            "human_verification_status":  "UNREVIEWED",
            "subsection_count":           len(sec.subsections),
            "uncertainty_reason":         sec.uncertainty_reason,
            "parser_version":            result.parser_version,
        }
        records.append(record)

    return records
