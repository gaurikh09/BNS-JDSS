"""
ai.extraction.hindi_ocr
───────────────────────
Tesseract (hin) OCR for the official Hindi PDFs, plus the layout facts that
the PDF text layer still gives us.

The India Code Hindi PDFs (Microsoft "Print To PDF") carry Devanagari glyphs
without a ToUnicode map, so the text layer has no Devanagari at all. It does
keep every Latin digit and punctuation mark with its exact position, and the
section numbers ("103.") as bold spans at a fixed indent. This module:

- OCRs the body column and both margin columns of each page separately
  (the marginal heading sits in the margin next to the section number);
- replaces OCR tokens that contain no Devanagari (numbers such as "(1)" or
  "2023", which Tesseract hin often misreads as "(|)") with the text-layer
  token printed at the same position, and inserts digit tokens OCR dropped;
- maps the ASCII "|" Tesseract emits for the danda to "।", and the systematic
  misreading of the explicit halant in this font (द्‌व read as "दूव") back to
  the printed conjunct (FIXES below).

All of these come from the same official PDF. No wording is invented.
Tesseract is called as a subprocess with an argument list (no shell).
"""
import io
import logging
import os
import re
import subprocess
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

OCR_DPI = 300
HEADER_BOTTOM_PT = 58.0     # running header and its rule end above this
FOOTER_TOP_PT = 786.0      # text runs to ~775pt on some BNSS pages; nothing is printed below
INK_THRESHOLD = 140         # grey level; the light IndiaCode watermark is above it
OCR_TIMEOUT_S = 120

_DEV = re.compile(r"[\u0900-\u0963\u0971-\u097F]")
_SECTION_NUM = re.compile(r"^(\d{1,3})\.$")

# Systematic Tesseract-hin misreadings of this font (explicit halant drawn as
# a separate stroke). Each maps the OCR output back to the printed conjunct.
FIXES: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"दूव"), "द्व"),                    # दूवारा -> द्वारा
    (re.compile(r"(?<=[\u0900-\u097F])दूध"), "द्ध"),  # सिदूध -> सिद्ध (word-initial दूध kept)
    (re.compile(r"दूय"), "द्य"),
    (re.compile(r"दूभ"), "द्भ"),
    # explicit-halant द्‌व read without the halant (the misread forms are not words)
    (re.compile(r"(?<![\u0900-\u097F])दवारा"), "द्वारा"),
    (re.compile(r"(?<![\u0900-\u097F])दवितीय"), "द्वितीय"),
    # the दृ ligature read as द्/द्द ("सद्श", "सद्दश", "साद्श्य", "साइश्य")
    (re.compile(r"सद्द?श(?=[\s,;।]|$)"), "सदृश"),
    (re.compile(r"सा[द्इ]{1,2}श्य"), "सादृश्य"),
    # the ह्न ligature read without the halant
    (re.compile(r"चिहन"), "चिह्न"),
    # "1" right after a digit read as a danda ("धारा 7।," = 71); a real danda follows a space
    (re.compile(r"(?<=\d)[।|]"), "1"),
    # roman item numbers (ii), (iii) read as Devanagari letters
    (re.compile(r"\(हा\)"), "(ii)"),
    (re.compile(r"\(ही\)"), "(iii)"),
]


@dataclass
class Word:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    conf: float


@dataclass
class Line:
    zone: str                 # body | heading | margin
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    confs: List[float] = field(default_factory=list)
    head_box: List[float] = field(default_factory=list)   # bbox of the first word
    paren_boxes: List[List[float]] = field(default_factory=list)  # words like "(|)" to re-read
    digit_boxes: List[List[float]] = field(default_factory=list)  # number words to re-read


@dataclass
class Anchor:
    number: str
    y0: float
    y1: float
    x0: float
    source: str = "text"      # text = bold span in the PDF text layer; ocr = OCR'd number line


@dataclass
class PageResult:
    page_no: int
    body_left: float
    body_right: float
    heading_side: str
    anchors: List[Anchor]
    lines: List[Line]
    error: str = ""
    raw: List[Dict] = field(default_factory=list)   # raw OCR words + text-layer tokens per zone

    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict) -> "PageResult":
        return cls(
            page_no=d["page_no"], body_left=d["body_left"], body_right=d["body_right"],
            heading_side=d["heading_side"],
            anchors=[Anchor(**a) for a in d["anchors"]],
            lines=[Line(**ln) for ln in d["lines"]],
            error=d.get("error", ""),
            raw=d.get("raw", []),
        )


# ── Tesseract ────────────────────────────────────────────────────────

def tesseract_args(cmd: str, tessdata_dir: str = "") -> List[str]:
    args = [cmd]
    if tessdata_dir:
        args += ["--tessdata-dir", tessdata_dir]
    return args


def tesseract_has_hindi(cmd: str, tessdata_dir: str = "") -> bool:
    try:
        r = subprocess.run(tesseract_args(cmd, tessdata_dir) + ["--list-langs"],
                           capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    out = (r.stdout + r.stderr).decode("utf-8", "ignore").split()
    return "hin" in out


def run_tesseract(png: bytes, cmd: str, tessdata_dir: str = "", psm: int = 6) -> str:
    """OCR one image (PNG bytes) and return Tesseract TSV. One retry."""
    args = tesseract_args(cmd, tessdata_dir) + ["stdin", "stdout", "-l", "hin",
                                                "--oem", "1", "--psm", str(psm), "tsv"]
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    last = ""
    for _ in range(2):
        try:
            r = subprocess.run(args, input=png, capture_output=True, timeout=OCR_TIMEOUT_S, env=env)
            if r.returncode == 0:
                return r.stdout.decode("utf-8", "replace")
            last = r.stderr.decode("utf-8", "replace")[:200]
        except subprocess.TimeoutExpired:
            last = "timeout"
    raise RuntimeError(f"tesseract failed: {last}")


def parse_tsv(tsv: str, off_x: float, off_y: float, scale: float) -> List[List[Word]]:
    """Parse Tesseract TSV into lines of words, in PDF points."""
    lines: Dict[Tuple[int, int, int], List[Word]] = {}
    order: List[Tuple[int, int, int]] = []
    for row in tsv.splitlines()[1:]:
        parts = row.split("\t")
        if len(parts) < 12 or parts[0] != "5":
            continue
        text = parts[11].strip()
        if not text:
            continue
        key = (int(parts[2]), int(parts[3]), int(parts[4]))
        left, top, w, h = (int(parts[i]) for i in (6, 7, 8, 9))
        word = Word(off_x + left / scale, off_y + top / scale,
                    off_x + (left + w) / scale, off_y + (top + h) / scale,
                    text, float(parts[10]))
        if key not in lines:
            lines[key] = []
            order.append(key)
        lines[key].append(word)
    return [sorted(lines[k], key=lambda w: w.x0) for k in order]


# ── Text-layer facts ─────────────────────────────────────────────────

def section_number_indent(doc) -> Optional[float]:
    """Most common x0 of bold 'N.' spans: the indent used for section numbers."""
    xs = Counter()
    for page in doc:
        for x0, _y0, _num, bold in _number_spans(page):
            if bold:
                xs[round(x0)] += 1
    return float(xs.most_common(1)[0][0]) if xs else None


def _number_spans(page):
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            for s in ln["spans"]:
                m = _SECTION_NUM.match(s["text"].strip())
                if m:
                    bold = bool(s["flags"] & 16) or "Bold" in s["font"]
                    yield s["bbox"][0], s["bbox"][1], m.group(1), bold


def page_anchors(page, indent: float) -> List[Anchor]:
    out = []
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            for s in ln["spans"]:
                t = s["text"].strip()
                m = _SECTION_NUM.match(t)
                bold = bool(s["flags"] & 16) or "Bold" in s["font"]
                if m and bold and abs(s["bbox"][0] - indent) <= 4:
                    out.append(Anchor(m.group(1), s["bbox"][1], s["bbox"][3], s["bbox"][0]))
    out.sort(key=lambda a: a.y0)
    return out


def text_tokens(page) -> List[Tuple[float, float, float, float, str]]:
    return [(w[0], w[1], w[2], w[3], w[4]) for w in page.get_text("words")
            if w[1] > HEADER_BOTTOM_PT and w[3] < FOOTER_TOP_PT and w[4] != "IndiaCode"]


def heading_side(page) -> str:
    """The marginal headings sit on the same side as the printed page number."""
    for w in page.get_text("words"):
        if w[3] < HEADER_BOTTOM_PT and w[4].isdigit():
            return "left" if w[0] < page.rect.width / 2 else "right"
    return "right" if page.number % 2 == 0 else "left"


# ── Image and columns ────────────────────────────────────────────────

def _page_gray(page, dpi: int = OCR_DPI):
    import fitz
    from PIL import Image
    pix = page.get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
    return Image.frombytes("L", (pix.width, pix.height), pix.samples)


def _binarise(img):
    return img.point(lambda v: 0 if v < INK_THRESHOLD else 255)


def detect_columns(bw, indent: float, scale: float) -> Tuple[float, float]:
    """
    Find the gutters left and right of the body column from the ink profile.
    Returns (body_left, body_right) in points.
    """
    w, h = bw.size
    top, bottom = int(HEADER_BOTTOM_PT * scale), int(FOOTER_TOP_PT * scale)
    crop = bw.crop((0, top, w, bottom))
    import numpy as np
    ink = (np.asarray(crop) == 0).sum(axis=0).tolist()   # ink pixels per column
    cw = len(ink)

    def widest_zero_run(lo_pt, hi_pt):
        lo, hi = max(0, int(lo_pt * scale)), min(cw, int(hi_pt * scale))
        best, cur_start, best_run = None, None, 0
        for x in range(lo, hi):
            if ink[x] == 0:
                if cur_start is None:
                    cur_start = x
                if x - cur_start + 1 > best_run:
                    best_run, best = x - cur_start + 1, (cur_start, x)
            else:
                cur_start = None
        return best

    left = widest_zero_run(indent - 75, indent - 12)
    right = widest_zero_run(indent + 290, indent + 390)
    body_left = (left[1] / scale) - 1 if left else indent - 30
    body_right = (right[0] / scale) + 1 if right else indent + 340
    return body_left, body_right


def _png(img) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ── Post-processing ──────────────────────────────────────────────────

def fix_ocr_glyphs(text: str) -> str:
    # Explicit-halant rendering comes out as virama + ZWNJ; store the plain conjunct.
    text = text.replace("\u094d\u200c", "\u094d").replace("\u094d\u200d", "\u094d")
    t = re.sub(r"(?<=[\u0900-\u097F)\]”’\"'])\s*\|(?=\s|$)", " ।", text)
    t = re.sub(r"(?:(?<=\s)|^)\|(?=\s|$)", "।", t)
    # The bold centred heading "दृष्टांत" (illustration) is read as "इष्टांत" or "इष्टात"
    if re.fullmatch(r"\s*[इद]\u0943?ष्टा\u0902?त\s*", t):
        return "दृष्टांत"
    for pat, rep in FIXES:
        t = pat.sub(rep, t)
    return re.sub(r"[ \t]+", " ", t).strip()


def _digit_count(text: str) -> int:
    return sum(c.isdigit() for c in text)


def _overlapping(w: Word, tokens, used) -> List[Tuple[float, int, str]]:
    hits = []
    for i, (x0, y0, x1, y1, t) in enumerate(tokens):
        if i in used:
            continue
        ov = min(w.x1, x1) - max(w.x0, x0)
        cy = (y0 + y1) / 2
        if ov > 0.3 * min(w.x1 - w.x0, x1 - x0) and w.y0 - 3 <= cy <= w.y1 + 3:
            hits.append((x0, i, t))
    return sorted(hits)


def _fix_digits_in_word(w: Word, tokens, used) -> None:
    """A Devanagari word with digits (e.g. "स्पष्टीकरण 4--"): take the digits
    from the text-layer tokens at the same place when every group is at least
    as long as the OCR group (the text layer sometimes holds only part of a number)."""
    ocr_digits = re.findall(r"\d+", w.text)
    if not ocr_digits:
        return
    hits = [h for h in _overlapping(w, tokens, used) if re.search(r"\d", h[2])]
    layer = [d for _, _, t in hits for d in re.findall(r"\d+", t)]
    if len(layer) == len(ocr_digits) and all(len(a) >= len(b) for a, b in zip(layer, ocr_digits)):
        it = iter(layer)
        w.text = re.sub(r"\d+", lambda m: next(it), w.text)
        used.update(i for _, i, _ in hits)


def fuse_tokens(lines: List[List[Word]], tokens) -> None:
    """
    Replace OCR words without Devanagari by the text-layer tokens printed at
    the same place (only when the text layer has at least as many digits),
    and insert digit tokens that OCR dropped. In place.
    """
    used = set()
    for words in lines:
        for w in words:
            if _DEV.search(w.text):
                _fix_digits_in_word(w, tokens, used)
                continue
            hits = _overlapping(w, tokens, used)
            if hits:
                joined = "".join(t for _, _, t in hits)
                if _digit_count(joined) >= _digit_count(w.text):
                    w.text = joined
                    w.conf = max(w.conf, 95.0)
                used.update(i for _, i, _ in hits)
    # Digit tokens with no OCR word: insert into the line they sit on
    for i, (x0, y0, x1, y1, t) in enumerate(tokens):
        if i in used or not any(c.isdigit() for c in t):
            continue
        cy = (y0 + y1) / 2
        for words in lines:
            if not words:
                continue
            ly0, ly1 = min(w.y0 for w in words), max(w.y1 for w in words)
            lx0, lx1 = min(w.x0 for w in words), max(w.x1 for w in words)
            if ly0 - 2 <= cy <= ly1 + 2 and lx0 - 40 <= x0 <= lx1 + 5:
                overlaps = any(min(w.x1, x1) - max(w.x0, x0) > 0 for w in words)
                if not overlaps:
                    words.append(Word(x0, y0, x1, y1, t, 95.0))
                    words.sort(key=lambda w: w.x0)
                    used.add(i)
                break


def _to_line(zone: str, words: List[Word]) -> Line:
    text = fix_ocr_glyphs(" ".join(w.text for w in words))
    w0 = words[0]
    return Line(zone, min(w.x0 for w in words), min(w.y0 for w in words),
                max(w.x1 for w in words), max(w.y1 for w in words), text,
                [w.conf for w in words if _DEV.search(w.text)],
                [w0.x0, w0.y0, w0.x1, w0.y1],
                [[w.x0, w.y0, w.x1, w.y1] for w in words if PAREN_ARTIFACT_WORD.match(w.text)],
                [[w.x0, w.y0, w.x1, w.y1] for w in words if DIGIT_WORD.match(w.text)])


# ── Number re-reading ────────────────────────────────────────────────
# Tesseract hin misreads a leading "1" of a section number as "4" or as the
# Devanagari digit, and drops the digit of "(1)" ("()", "(|)", "(।)"). These
# words are re-read with Tesseract 'eng' and a digit whitelist; the reading is
# used only when it is a clean number.

_NUMBERISH = re.compile(r"^[0-9\u0966-\u096F]{1,4}\s?[.,]?$")
# A number inside the text ("124,", "(4)", "2023"): hin sometimes reads 1 as 4
DIGIT_WORD = re.compile(r"^\(?[0-9]{1,4}\)?[,.;:]?$")
PAREN_ARTIFACT_WORD = re.compile(r"^\(\s*[|lI!\u0964]?\s*\)[,;:]?$")
_PAREN_IN_TEXT = re.compile(r"\(\s*[|lI!\u0964]?\s*\)")


def number_candidates(page: PageResult, indent: float) -> List[Tuple[str, List[float]]]:
    """(key, box) of every word to re-read on the page."""
    out = []
    for ln in page.lines:
        if ln.zone != "body":
            continue
        first = ln.text.split(" ", 1)[0]
        if ln.head_box and abs(ln.x0 - indent) <= 5 and _NUMBERISH.match(first) \
                and any(c.isdigit() for c in first):
            out.append((f"s{ln.head_box[1]:.1f}", ln.head_box))
        for b in ln.paren_boxes:
            out.append((f"p{b[1]:.1f}:{b[0]:.1f}", b))
        for b in ln.digit_boxes:
            out.append((f"d{b[1]:.1f}:{b[0]:.1f}", b))
    return out


def read_numbers(pdf_path: str, page_no: int, boxes: List[List[float]], cmd: str,
                 tessdata_dir: str = "") -> List[str]:
    """Re-read each box with Tesseract eng; returns "103" / "(1)" or "" per box."""
    import fitz
    doc = fitz.open(pdf_path)
    scale = OCR_DPI / 72.0
    bw = _binarise(_page_gray(doc[page_no]))
    out = []
    for x0, y0, x1, y1 in boxes:
        crop = bw.crop((int((x0 - 3) * scale), int((y0 - 3) * scale),
                        int((x1 + 2) * scale), int((y1 + 3) * scale)))
        args = tesseract_args(cmd, tessdata_dir) + [
            "stdin", "stdout", "-l", "eng", "--oem", "1", "--psm", "7",
            "-c", "tessedit_char_whitelist=0123456789.()"]
        try:
            r = subprocess.run(args, input=_png(crop), capture_output=True, timeout=OCR_TIMEOUT_S,
                               env=dict(os.environ, OMP_THREAD_LIMIT="1"))
            txt = r.stdout.decode("utf-8", "replace").strip()
        except subprocess.SubprocessError:
            txt = ""
        m = (re.fullmatch(r"(\d{1,4})[.,]?", txt) or re.fullmatch(r"(\(\d{1,2}\))", txt)
             or re.fullmatch(r"\(?(\d{1,4})\)?[.,]?", txt))
        out.append(m.group(1) if m else "")
    return out


def apply_numbers(page: PageResult, indent: float, readings: Dict[str, str]) -> None:
    """Put the re-read numbers into the line texts (in place)."""
    for ln in page.lines:
        if ln.zone != "body":
            continue
        first, _, rest = ln.text.partition(" ")
        if ln.head_box and abs(ln.x0 - indent) <= 5 and _NUMBERISH.match(first):
            num = readings.get(f"s{ln.head_box[1]:.1f}", "")
            if num and not num.startswith("("):
                # replace the digits only; the printed punctuation stays
                ln.text = re.sub(r"^[0-9\u0966-\u096F]{1,4}", num, ln.text, count=1)
        if ln.paren_boxes:
            fixes = iter([readings.get(f"p{b[1]:.1f}:{b[0]:.1f}", "") for b in ln.paren_boxes])

            def repl(m):
                v = next(fixes, "")
                return v if v.startswith("(") else m.group(0)
            ln.text = _PAREN_IN_TEXT.sub(repl, ln.text)
        if ln.digit_boxes:
            _apply_digit_words(ln, readings)


def _apply_digit_words(ln: Line, readings: Dict[str, str]) -> None:
    """
    Replace the digits of each number word by the eng re-reading when the
    reading has the same number of digits or one more (a dropped leading 1).
    Skipped when the number words cannot be paired with their boxes.
    """
    toks = ln.text.split(" ")
    idx = [i for i, t in enumerate(toks) if DIGIT_WORD.match(t)]
    if len(idx) != len(ln.digit_boxes):
        return
    for i, b in zip(idx, ln.digit_boxes):
        new = re.sub(r"\D", "", readings.get(f"d{b[1]:.1f}:{b[0]:.1f}", ""))
        old = re.sub(r"\D", "", toks[i])
        if new and new != old and len(old) <= len(new) <= len(old) + 1:
            toks[i] = toks[i].replace(old, new, 1)
    ln.text = " ".join(toks)


def finalise_page(page: PageResult) -> PageResult:
    """
    Build the line texts from the raw OCR words kept in the cache: fuse the
    text-layer tokens per zone and apply the glyph fixes. Pages without raw
    words (text-layer pages) are returned unchanged.
    """
    if not page.raw:
        return page
    lines: List[Line] = []
    for zone in page.raw:
        word_lines = [[Word(*w) for w in wl] for wl in zone["lines"]]
        fuse_tokens(word_lines, [tuple(t) for t in zone["tokens"]])
        for words in word_lines:
            if words:
                ln = _to_line(zone["label"], words)
                if ln.text:
                    lines.append(ln)
    lines.sort(key=lambda ln: (ln.zone != "body", ln.y0))
    page.lines = lines
    return page


# ── Page extraction ──────────────────────────────────────────────────

def extract_page(pdf_path: str, page_no: int, indent: float, cmd: str, tessdata_dir: str = "") -> Dict:
    """
    OCR one page (body, left and right margin separately). Returns
    PageResult.to_dict() with the raw OCR words and text-layer tokens per
    zone in `raw`; finalise_page() turns them into lines.
    """
    import fitz
    doc = fitz.open(pdf_path)
    page = doc[page_no]
    scale = OCR_DPI / 72.0
    gray = _page_gray(page)
    bw = _binarise(gray)
    body_left, body_right = detect_columns(bw, indent, scale)
    side = heading_side(page)
    anchors = page_anchors(page, indent)
    tokens = text_tokens(page)
    w_pt, top, bottom = page.rect.width, HEADER_BOTTOM_PT, FOOTER_TOP_PT
    zones = {
        "body": (body_left - 2, body_right + 2),
        "left": (0, body_left - 3),
        "right": (body_right + 3, w_pt),
    }
    raw = []
    error = ""
    for zone, (x0, x1) in zones.items():
        if x1 - x0 < 10:
            continue
        crop = bw.crop((int(x0 * scale), int(top * scale), int(x1 * scale), int(bottom * scale)))
        if crop.getextrema()[0] == 255:   # blank
            continue
        try:
            tsv = run_tesseract(_png(crop), cmd, tessdata_dir, psm=6 if zone == "body" else 4)
        except RuntimeError as exc:
            error = str(exc)
            logger.warning("OCR failed on page %d (%s): %s", page_no, zone, exc)
            continue
        word_lines = parse_tsv(tsv, x0, top, scale)
        label = "body" if zone == "body" else ("heading" if zone == side else "margin")
        raw.append({
            "label": label,
            "lines": [[[w.x0, w.y0, w.x1, w.y1, w.text, w.conf] for w in wl] for wl in word_lines],
            "tokens": [list(t) for t in tokens if x0 <= (t[0] + t[2]) / 2 <= x1],
        })
    result = PageResult(page_no, round(body_left, 1), round(body_right, 1), side,
                        anchors, [], error, raw)
    return finalise_page(result).to_dict()
