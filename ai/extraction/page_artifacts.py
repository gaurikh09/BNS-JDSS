"""
ai.extraction.page_artifacts
─────────────────────────────
Remove PDF page furniture that leaked into extracted statutory text:

* a line holding only a page number, and
* the running page header, e.g. "THE BHARATIYA NAGARIK SURAKSHA SANHITA, 2023".

These are not statutory text. The rules are deliberately narrow so that real
text is never removed:

1. A running header line is removed, together with a page-number line directly
   above it (BNSS layout, where the printed page number differs from the PDF
   page).
2. A bare-number line is removed only if its value is a page of the section
   (page_start to page_end inclusive), which is how BNS and BSA print page
   numbers at the top of each page.

Every other line, including a lone number that fits neither rule, is kept.
"""

import re
from typing import List, Optional

_NUMBER_LINE = re.compile(r"^[ \t]*(\d{1,3})[ \t]*$")
_RUNNING_HEADER = re.compile(
    r"^[ \t]*THE BHARATIYA (?:NAGARIK SURAKSHA SANHITA|NYAYA SANHITA|SAKSHYA ADHINIYAM),? 2023[ \t]*$"
)


def _previous_nonblank(lines: List[str], index: int) -> Optional[int]:
    j = index - 1
    while j >= 0 and not lines[j].strip():
        j -= 1
    return j if j >= 0 else None


def clean_page_artifacts(
    text: str,
    page_start: Optional[int] = None,
    page_end: Optional[int] = None,
) -> str:
    """Return text without page-number lines and running headers."""
    if not text:
        return text
    lines = text.split("\n")
    drop = set()

    for i, line in enumerate(lines):
        if _RUNNING_HEADER.match(line):
            drop.add(i)
            prev = _previous_nonblank(lines, i)
            if prev is not None and _NUMBER_LINE.match(lines[prev]):
                drop.add(prev)

    if page_start and page_end:
        for i, line in enumerate(lines):
            m = _NUMBER_LINE.match(line)
            if m and page_start <= int(m.group(1)) <= page_end:
                drop.add(i)

    if not drop:
        return text
    kept = [line for i, line in enumerate(lines) if i not in drop]
    return "\n".join(kept)
