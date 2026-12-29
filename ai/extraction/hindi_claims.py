"""
ai.extraction.hindi_claims
--------------------------
Checks and cleans the LLM's claim extraction for a Hindi submission.

The model is asked to copy each claim and its source passage word for word.
This module verifies that instead of trusting it: a Hindi claim is
`span_verified` only when its text (or source passage) occurs in the
submission after normalisation. English glosses are kept only when they
contain no Devanagari, and they are always labelled unverified in the UI.
"""
import difflib
import re
from typing import Dict, List

from .language import normalise_for_match, devanagari_share

# A span that is not found verbatim still counts as verified when a window of
# the source matches it at least this closely (OCR/spacing noise, not rewrites).
FUZZY_THRESHOLD = 0.92
# Below this share of verified claims the whole extraction is called unreliable.
RELIABLE_SHARE = 0.7


def span_in_text(span: str, text: str) -> bool:
    s, t = normalise_for_match(span), normalise_for_match(text)
    if not s or not t:
        return False
    if s in t:
        return True
    if len(s) < 12:
        return False
    # fuzzy: best matching window of the same length
    sm = difflib.SequenceMatcher(None, t, s, autojunk=False)
    m = sm.find_longest_match(0, len(t), 0, len(s))
    if m.size < 0.6 * len(s):
        return False
    start = max(0, m.a - m.b)
    window = t[start:start + len(s) + 8]
    return difflib.SequenceMatcher(None, window, s, autojunk=False).ratio() >= FUZZY_THRESHOLD


def check_hindi_claims(raw: Dict, source_text: str, english_gloss_mode: bool = False) -> Dict:
    """
    Return `raw` with each claim marked: language, span_verified, claim_text_en.
    Adds raw["hindi_check"] = {claims, verified, share, reliable}.
    """
    claims_in = raw.get("claims") or []
    out: List[dict] = []
    verified = 0
    for item in claims_in:
        if isinstance(item, str):
            item = {"claim_text": item}
        if not isinstance(item, dict):
            continue
        text = str(item.get("claim_text") or "").strip()
        passage = str(item.get("source_passage") or "").strip()
        gloss = str(item.get("claim_text_en") or "").strip()
        if gloss and re.search(r"[\u0900-\u097F]", gloss):
            gloss = ""  # a "gloss" in Devanagari is not an English gloss
        if english_gloss_mode:
            # claim_text is English; the Hindi evidence is the source passage
            ok = bool(passage) and span_in_text(passage, source_text)
            item["claim_text_en"] = text
            item["language"] = "en"
        else:
            ok = (span_in_text(text, source_text) if text and devanagari_share(text) > 0.5 else False) \
                or (bool(passage) and span_in_text(passage, source_text))
            item["claim_text_en"] = gloss
            item["language"] = "hi" if devanagari_share(text) > 0.5 else "en"
        item["span_verified"] = bool(ok)
        verified += 1 if ok else 0
        out.append(item)
    raw["claims"] = out
    share = (verified / len(out)) if out else 0.0
    raw["hindi_check"] = {
        "claims": len(out), "verified": verified, "share": round(share, 3),
        "reliable": bool(out) and share >= RELIABLE_SHARE,
        "mode": "english_gloss" if english_gloss_mode else "hindi",
    }
    return raw
