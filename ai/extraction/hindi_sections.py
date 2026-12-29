"""
ai.extraction.hindi_sections
────────────────────────────
Split OCR'd Hindi pages (hindi_ocr.PageResult) into sections and match them
to the English sections by number.

Section starts come from the PDF text layer: the bold "N." span at the act's
section-number indent (hindi_ocr.page_anchors). They are accepted under a
sequence rule:

- the exact next expected number is accepted (an OCR'd number line, used where
  the number has no text layer, also needs a marginal heading next to it);
- a later number within MAX_SKIP is accepted only if a marginal heading sits
  next to it (the stronger heading test) or every skipped number's English
  heading says omitted/repealed; the skipped numbers become `missing` with
  reason `skipped_in_sequence`;
- anything else (going backwards, a repeat, a far jump) is body text and is
  listed in the report.

The wording is never changed. Only whitespace is rearranged: soft line breaks
are joined, and a line break is kept before indented lines, "(" items and
provisos / explanations / illustrations.
"""
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from ai.extraction.hindi_ocr import Anchor, Line, PageResult

MAX_SKIP = 5
INDENT_PT = 8.0
CENTER_MARGIN = 0.12
HEADING_WINDOW = (-8.0, 10.0)        # heading block top relative to the number's y0
HEADING_GAP_PT = 9.0                  # marginal-note line pitch is ~12.7pt (gap up to ~7pt)

_KEEP_BREAK = re.compile(r"^(\(|\d+\)|परन्तु|परंतु|स्पष्टीकरण|दृष्टांत|दृष्टान्त|अपवाद|टिप्पण)")
_TRAILING_HEADING = re.compile(r"^(अध्याय|भाग)(?=\s|$)")
_END_OF_ACT = re.compile(r"^((प्रथम|पहली|द्वितीय|दूसरी|तृतीय|तीसरी)\s+)?अनुसूची(?=\s|$|[,.।])")
_OMITTED = re.compile(r"\b(omitted|repealed)\b", re.I)


@dataclass
class ParsedHindiSection:
    number: str
    title: str
    text: str
    page_start: int
    page_end: int
    method: str = "ocr"
    confs: List[float] = field(default_factory=list)
    skip_reason: str = ""
    y_start: float = 0.0               # y of the number on page_start
    y_end: Optional[float] = None      # y of the next section on page_end, None = page bottom

    @property
    def ocr_conf(self) -> Optional[float]:
        return round(sum(self.confs) / len(self.confs), 2) if self.confs else None


@dataclass
class SplitReport:
    sections: Dict[str, ParsedHindiSection]
    skipped: Dict[str, str]                       # number -> reason (missing)
    ignored_candidates: List[Tuple[str, int, str]]  # (number, page, reason)


def _is_centered(ln: Line, page: PageResult) -> bool:
    width = page.body_right - page.body_left
    left, right = ln.x0 - page.body_left, page.body_right - ln.x1
    return (left > CENTER_MARGIN * width and right > CENTER_MARGIN * width
            and abs(left - right) < 0.08 * width)


def _is_closing_heading(ln: Line, page: PageResult) -> bool:
    """A centred chapter / part title line (no item number, no closing danda)."""
    t = ln.text.strip()
    return _is_centered(ln, page) and not t.startswith("(") and not t.endswith(("।", ";", ":"))


def _heading_blocks(page: PageResult) -> List[List[Line]]:
    lines = sorted((ln for ln in page.lines if ln.zone == "heading"), key=lambda ln: ln.y0)
    # a new marginal note starts level with each section number
    starts = [a.y0 for a in page.anchors] + [
        ln.y0 for ln in page.lines if ln.zone == "body" and _OCR_NUMBER.match(ln.text)]
    blocks: List[List[Line]] = []
    for ln in lines:
        new_note = any(abs(ln.y0 - y) < 4 for y in starts)
        if blocks and not new_note and ln.y0 - blocks[-1][-1].y1 < HEADING_GAP_PT:
            blocks[-1].append(ln)
        else:
            blocks.append([ln])
    return blocks


def _heading_for(page: PageResult, y0: float) -> str:
    lo, hi = HEADING_WINDOW
    for block in _heading_blocks(page):
        if lo <= block[0].y0 - y0 <= hi:
            return join_heading([ln.text for ln in block])
    return ""


def join_heading(parts: Sequence[str]) -> str:
    out = ""
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if out.endswith("-"):
            out += p
        else:
            out = f"{out} {p}" if out else p
    # Marginal notes carry no full stops; a "." after a Devanagari word there is OCR noise.
    out = re.sub(r"(?<=[\u0900-\u097F])\s*\.+(?=\s|$)", "", out)
    out = re.sub(r"(?<=\s)\.+(?=\s)", "", out)
    out = re.sub(r"\s{2,}", " ", out)
    return re.sub(r"\s*[।.]\s*$", "", out).strip()


def join_lines(items: Sequence[Tuple[str, bool]]) -> str:
    """items: (text, starts_paragraph). Joins soft line breaks."""
    out = ""
    for text, para in items:
        text = text.strip()
        if not text:
            continue
        if not out:
            out = text
        elif para or _KEEP_BREAK.match(text):
            out += "\n" + text
        elif out.endswith("-"):
            out += text
        else:
            out += " " + text
    return out


_OCR_NUMBER = re.compile(r"^(\d{1,3})\s?[.,]?(?=\s|$)")  # the dot is sometimes lost; a heading is still required     # \d also matches Devanagari digits
_DEV_DIGITS = {0x0966 + i: str(i) for i in range(10)}
INDENT_TOLERANCE_PT = 5.0


def page_starts(page: PageResult, indent: Optional[float]) -> List[Anchor]:
    """
    Section-number candidates on a page: the text-layer anchors, plus OCR body
    lines that begin with "N." at the section-number indent (on pages where
    the number is drawn in the Devanagari font and has no text layer).
    """
    starts = list(page.anchors)
    if indent is not None:
        for ln in page.lines:
            if ln.zone != "body" or abs(ln.x0 - indent) > INDENT_TOLERANCE_PT:
                continue
            m = _OCR_NUMBER.match(ln.text)
            if not m:
                continue
            if any(abs(a.y0 - ln.y0) < 6 for a in starts):
                continue
            num = m.group(1).translate(_DEV_DIGITS)
            starts.append(Anchor(num, ln.y0 - 1, ln.y1, ln.x0, "ocr"))
    return sorted(starts, key=lambda a: a.y0)


def split_sections(
    pages: Sequence[PageResult],
    expected: Sequence[str],
    english_headings: Optional[Dict[str, str]] = None,
    indent: Optional[float] = None,
) -> SplitReport:
    english_headings = english_headings or {}
    pages = sorted(pages, key=lambda p: p.page_no)

    # 1. accept starts under the sequence rule
    accepted: List[Tuple[str, int, float, str]] = []    # number, page index, y0, skip_reason
    skipped: Dict[str, str] = {}
    ignored: List[Tuple[str, int, str]] = []
    pos = 0
    for pi, page in enumerate(pages):
        for a in page_starts(page, indent):
            if pos >= len(expected):
                ignored.append((a.number, page.page_no, "after_last_section"))
                continue
            if a.number == expected[pos]:
                # An OCR'd number line (not bold in the text layer) could be a
                # numbered item inside the open section: it needs a marginal heading.
                if a.source == "ocr" and not _heading_for(page, a.y0):
                    ignored.append((a.number, page.page_no, "ocr_number_without_heading"))
                    continue
                accepted.append((a.number, pi, a.y0, ""))
                pos += 1
                continue
            ahead = list(expected[pos + 1: pos + 1 + MAX_SKIP])
            if a.number in ahead:
                gap = list(expected[pos: pos + 1 + ahead.index(a.number)])
                has_heading = bool(_heading_for(page, a.y0))
                all_omitted = all(_OMITTED.search(english_headings.get(n, "")) for n in gap)
                if has_heading or all_omitted:
                    why = "heading_shape" if has_heading else "english_omitted"
                    for n in gap:
                        skipped[n] = why
                    accepted.append((a.number, pi, a.y0, f"skipped {','.join(gap)} ({why})"))
                    pos += len(gap) + 1
                    continue
                ignored.append((a.number, page.page_no, "jump_without_heading"))
                continue
            reason = "repeat_or_backwards" if a.number in expected[:pos] else "not_expected_here"
            ignored.append((a.number, page.page_no, reason))

    # 2. collect the body lines of each accepted section
    sections: Dict[str, ParsedHindiSection] = {}
    for k, (num, pi, y0, skip_reason) in enumerate(accepted):
        end = accepted[k + 1] if k + 1 < len(accepted) else None
        collected: List[Tuple[Line, PageResult]] = []
        last_pi = pi
        for qi in range(pi, len(pages)):
            page = pages[qi]
            if end is not None and qi > end[1]:
                break
            for ln in sorted((x for x in page.lines if x.zone == "body"), key=lambda x: x.y0):
                cy = (ln.y0 + ln.y1) / 2
                if qi == pi and cy < y0 - 2:
                    continue
                if end is not None and qi == end[1] and cy >= end[2] - 2:
                    continue
                collected.append((ln, page))
                last_pi = qi
        if end is None:        # last section: stop at the schedule
            for i, (ln, _p) in enumerate(collected):
                if i > 0 and _END_OF_ACT.match(ln.text):
                    collected = collected[:i]
                    break
        # drop the chapter / part headings that close the block
        while collected and (_is_closing_heading(collected[-1][0], collected[-1][1])
                             or _TRAILING_HEADING.match(collected[-1][0].text)):
            collected.pop()
        items = [(ln.text, ln.x0 >= p.body_left + INDENT_PT or _is_centered(ln, p)) for ln, p in collected]
        if items:   # the section number is printed "N." ("N," is an OCR misreading of the dot)
            items[0] = (re.sub(r"^(\d{1,3})\s?[.,]?(?=\s)", r"\1.", items[0][0]), items[0][1])
        confs = [c for ln, _ in collected for c in ln.confs]
        sections[num] = ParsedHindiSection(
            number=num,
            title=_heading_for(pages[pi], y0),
            text=join_lines(items),
            page_start=pages[pi].page_no,
            page_end=pages[last_pi].page_no if collected else pages[pi].page_no,
            confs=confs,
            skip_reason=skip_reason,
            y_start=y0,
            y_end=end[2] if end is not None and end[1] == last_pi else None,
        )
    return SplitReport(sections, skipped, ignored)
