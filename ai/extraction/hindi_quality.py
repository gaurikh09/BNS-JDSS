"""
ai.extraction.hindi_quality
───────────────────────────
Pure functions that measure Devanagari text quality and decide whether an
extracted Hindi section can be stored.

Nothing here edits wording. normalise_hindi() is used for matching and for
the checks; the stored text keeps the digits as printed.

Statuses and reason codes are listed once in HindiReason. An advisory code
(currently only NO_HEADING) may be attached to a verified row.
"""
import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple

# ── Thresholds (initial values, checked on probe pages; never loosened) ──
MIN_TEXT_CHARS = 20
MIN_DEVANAGARI_SHARE = 0.90
MAX_LATIN_SHARE = 0.03
MAX_LEGACY_SIGNATURE = 0.02
MAX_MATRA_SUSPECT = 0.005
LENGTH_RATIO = (0.6, 2.2)
LENGTH_RATIO_SHORT = (0.4, 3.0)      # English text under SHORT_ENGLISH chars
SHORT_ENGLISH = 200
MIN_NUMBER_JACCARD = 0.6             # applied when English has >= 3 integers
MIN_OCR_MEAN_CONF = 80.0
MAX_LOW_CONF_SHARE = 0.10            # share of words with confidence < LOW_CONF
LOW_CONF = 50.0
MERGED_FACTOR = 6.0
MAX_TITLE_CHARS = 500

PAGE_MIN_LETTERS = 80
PAGE_EMPTY_LETTERS = 20
PAGE_MIN_SHARE = 0.85
PAGE_MAX_LEGACY = 0.05

MARKER_WORDS = ("धारा", "अध्याय", "संहिता", "अधिनियम")


class HindiReason:
    """Every reason code with the status it implies."""
    # needs_review
    EMPTY = "empty"
    LOW_DEVANAGARI_SHARE = "low_devanagari_share"
    LATIN_GARBAGE = "latin_garbage"
    LEGACY_FONT = "legacy_font"
    MATRA_ORDER = "matra_order"
    LENGTH_RATIO = "length_ratio"
    NUMBERS_MISMATCH = "numbers_mismatch"
    LOW_OCR_CONFIDENCE = "low_ocr_confidence"
    HEADING_TOO_LONG = "heading_too_long"
    OCR_ARTIFACT = "ocr_artifact"
    OCR_FAILED = "ocr_failed"
    # missing
    NO_NUMBER = "no_number"
    SKIPPED_IN_SEQUENCE = "skipped_in_sequence"
    NO_PDF = "no_pdf"
    # unmatched
    AMBIGUOUS_NUMBER = "ambiguous_number"
    MERGED_SECTIONS = "merged_sections"
    # Hindi block without an English row (report only)
    NO_ENGLISH_SECTION = "no_english_section"
    BAD_NUMBER = "bad_number"
    # advisory, may sit on a verified row
    NO_HEADING = "no_heading"

    STATUS = {
        EMPTY: "needs_review", LOW_DEVANAGARI_SHARE: "needs_review",
        LATIN_GARBAGE: "needs_review", LEGACY_FONT: "needs_review",
        MATRA_ORDER: "needs_review", LENGTH_RATIO: "needs_review",
        NUMBERS_MISMATCH: "needs_review", LOW_OCR_CONFIDENCE: "needs_review",
        HEADING_TOO_LONG: "needs_review", OCR_FAILED: "needs_review",
        OCR_ARTIFACT: "needs_review",
        NO_NUMBER: "missing", SKIPPED_IN_SEQUENCE: "missing", NO_PDF: "missing",
        AMBIGUOUS_NUMBER: "unmatched", MERGED_SECTIONS: "unmatched",
        NO_ENGLISH_SECTION: "report_only", BAD_NUMBER: "report_only",
        NO_HEADING: "advisory",
    }


_DEV_DIGITS = {ord(c): str(i) for i, c in enumerate("०१२३४५६७८९")}
_ZW = {0x200C: None, 0x200D: None}


def normalise_hindi(text: str) -> str:
    """NFC, drop ZWJ/ZWNJ, collapse whitespace, Devanagari digits to ASCII."""
    t = unicodedata.normalize("NFC", text or "").translate(_ZW).translate(_DEV_DIGITS)
    return re.sub(r"\s+", " ", t).strip()


def _is_dev_letter(ch: str) -> bool:
    o = ord(ch)
    return 0x0900 <= o <= 0x097F and not (0x0966 <= o <= 0x096F) and o not in (0x0964, 0x0965, 0x0970)


def _letters(text: str) -> Tuple[int, int, int]:
    """(devanagari letters+marks, latin letters, other alphabetic)."""
    dev = lat = oth = 0
    for ch in text or "":
        if _is_dev_letter(ch):
            dev += 1
        elif ch.isascii() and ch.isalpha():
            lat += 1
        elif ch.isalpha():
            oth += 1
    return dev, lat, oth


def devanagari_share(text: str) -> float:
    dev, lat, oth = _letters(text)
    total = dev + lat + oth
    return dev / total if total else 0.0


def latin_share(text: str) -> float:
    dev, lat, oth = _letters(text)
    total = dev + lat + oth
    return lat / total if total else 0.0


def legacy_font_signature(text: str) -> float:
    """Share of Latin-1 Supplement / Latin Extended / Private Use characters."""
    chars = [c for c in text or "" if not c.isspace()]
    if not chars:
        return 0.0
    bad = sum(1 for c in chars if 0x00A0 <= ord(c) <= 0x024F or 0xE000 <= ord(c) <= 0xF8FF)
    return bad / len(chars)


def marker_hits(text: str) -> Dict[str, int]:
    return {w: (text or "").count(w) for w in MARKER_WORDS}


_MATRA = re.compile(r"[\u093E-\u094F\u0901-\u0903]")


def matra_order_suspect(text: str) -> float:
    """Share of tokens that start with a dependent vowel sign or sign mark."""
    toks = [t for t in re.split(r"[\s\u0964\u0965,.;:()\[\]\"'“”‘’—–-]+", text or "") if t]
    dev_toks = [t for t in toks if _is_dev_letter(t[0])]
    if not dev_toks:
        return 0.0
    bad = sum(1 for t in dev_toks if _MATRA.match(t))
    return bad / len(dev_toks)


@dataclass
class PageProbe:
    share: float
    legacy: float
    markers: Dict[str, int]
    letters: int
    verdict: str          # unicode_ok | empty | broken


def probe_page(page_text: str) -> PageProbe:
    dev, lat, oth = _letters(page_text)
    letters = dev + lat + oth
    share = dev / letters if letters else 0.0
    legacy = legacy_font_signature(page_text)
    if letters < PAGE_EMPTY_LETTERS:
        verdict = "empty"       # no usable text layer (scanned or unmapped glyphs)
    elif letters >= PAGE_MIN_LETTERS and share >= PAGE_MIN_SHARE and legacy < PAGE_MAX_LEGACY \
            and matra_order_suspect(page_text) <= MAX_MATRA_SUSPECT:
        verdict = "unicode_ok"
    else:
        verdict = "broken"
    return PageProbe(round(share, 4), round(legacy, 4), marker_hits(page_text), letters, verdict)


_INT = re.compile(r"\d+")
# A numbered item whose number OCR lost, e.g. "()" or "(|)" for "(1)"
_ARTIFACT = re.compile(r"\(\s*[|lI!\u0964]?\s*\)")


def integers(text: str) -> set:
    return set(_INT.findall(normalise_hindi(text)))


def check_section(
    text_hi: str,
    title_hi: str,
    english_text: str,
    method: str,
    word_confs: Optional[Iterable[float]] = None,
) -> Tuple[str, List[str]]:
    """
    Apply the reliability rules. Returns (status, reasons); status is
    'verified' or 'needs_review' / 'unmatched'. reasons lists every failing
    rule (first one is the stored reason); advisory codes are appended for
    verified rows.
    """
    reasons: List[str] = []
    t = normalise_hindi(text_hi)
    eng = english_text or ""
    if len(t) < MIN_TEXT_CHARS:
        reasons.append(HindiReason.EMPTY)
    if devanagari_share(t) < MIN_DEVANAGARI_SHARE:
        reasons.append(HindiReason.LOW_DEVANAGARI_SHARE)
    if latin_share(t) > MAX_LATIN_SHARE:
        reasons.append(HindiReason.LATIN_GARBAGE)
    if legacy_font_signature(t) >= MAX_LEGACY_SIGNATURE:
        reasons.append(HindiReason.LEGACY_FONT)
    if matra_order_suspect(t) > MAX_MATRA_SUSPECT:
        reasons.append(HindiReason.MATRA_ORDER)
    if _ARTIFACT.search(t):
        reasons.append(HindiReason.OCR_ARTIFACT)
    if eng:
        ratio = len(t) / max(1, len(eng))
        lo, hi = LENGTH_RATIO_SHORT if len(eng) < SHORT_ENGLISH else LENGTH_RATIO
        if len(t) > MERGED_FACTOR * len(eng):
            return "unmatched", [HindiReason.MERGED_SECTIONS]
        if not (lo <= ratio <= hi):
            reasons.append(HindiReason.LENGTH_RATIO)
        en_ints = integers(eng)
        if len(en_ints) >= 3:
            # the Hindi block starts with its own number ("22."), which the English text omits
            hi_ints = integers(re.sub(r"^\s*\d{1,3}\s*\.\s*", "", t))
            jac = len(en_ints & hi_ints) / len(en_ints | hi_ints)
            if jac < MIN_NUMBER_JACCARD:
                reasons.append(HindiReason.NUMBERS_MISMATCH)
    if method == "ocr":
        confs = [c for c in (word_confs or []) if c is not None and c >= 0]
        if not confs:
            reasons.append(HindiReason.OCR_FAILED)
        else:
            mean = sum(confs) / len(confs)
            low = sum(1 for c in confs if c < LOW_CONF) / len(confs)
            if mean < MIN_OCR_MEAN_CONF or low > MAX_LOW_CONF_SHARE:
                reasons.append(HindiReason.LOW_OCR_CONFIDENCE)
    if len(title_hi or "") > MAX_TITLE_CHARS:
        reasons.append(HindiReason.HEADING_TOO_LONG)
    if reasons:
        return "needs_review", reasons
    advisory = [] if (title_hi or "").strip() else [HindiReason.NO_HEADING]
    return "verified", advisory
