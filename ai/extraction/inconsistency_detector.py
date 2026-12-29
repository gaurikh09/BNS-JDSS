"""
ai.extraction.inconsistency_detector
──────────────────────────────────────
Diff-based detection of inconsistencies between two witness statements.

Design principles
-----------------
1. The detector identifies textual differences and explains why they may
   matter legally.  It does NOT determine credibility, truthfulness, or
   reliability of any witness.
2. All output is labelled as AI-generated and flagged for human review.
3. The detector never accuses a witness of lying — it flags passages that
   differ and asks a question about the difference.
4. Findings are graded LOW / MEDIUM / HIGH based on the nature and size
   of the divergence, not on any inference about intent.

Algorithm
---------
Phase 1 (current): Rule-based diff approach using Python's difflib.
  1. Split each statement into sentences.
  2. Compute a SequenceMatcher diff on the sentence lists.
  3. For each REPLACE operation (sentence present in A but different in B),
     apply keyword heuristics to estimate legal relevance.
  4. Return a list of finding dicts.

Phase 2 (future, when LLM available): LLM-assisted comparison using the
  structured prompt in ai/prompts/templates.py.  The LLM adapter is
  injected so this module can be tested without a real model.

No external ML libraries are required — difflib is part of Python stdlib.
"""

import re
import difflib
import logging
from typing import List, Dict

logger = logging.getLogger(__name__)

# ── Legal relevance heuristics ─────────────────────────────────────────
# Words whose presence in a changed sentence raises the severity estimate.

_HIGH_RELEVANCE_KEYWORDS = {
    # People / identification
    "accused", "defendant", "complainant", "victim", "attacker", "person",
    # Time — exact times matter in alibis
    "time", "hour", "minutes", "o'clock", "pm", "am", "night", "evening",
    "morning", "day", "date",
    # Location — scene of offence
    "place", "location", "street", "road", "house", "shop", "where",
    # Weapon / instrument
    "weapon", "knife", "rod", "stick", "gun", "instrument", "used",
    # Physical description
    "height", "weight", "colour", "color", "clothes", "wearing", "face",
    # Quantity / value
    "rupees", "amount", "cash", "money", "stolen", "took", "carried",
    # Action verbs critical in offence description
    "hit", "stabbed", "pushed", "shot", "grabbed", "snatched", "ran",
    "fled", "saw", "heard", "identified", "recognised", "recognized",
}

_MEDIUM_RELEVANCE_KEYWORDS = {
    "said", "told", "stated", "informed", "claimed",
    "before", "after", "then", "next", "earlier", "later",
    "first", "second", "third",
    "alone", "together", "accompanied",
    "seen", "noticed", "observed",
}


def _split_sentences(text: str) -> List[str]:
    """
    Split text into sentences, preserving non-empty, stripped strings.
    Handles common sentence-ending punctuation and newlines.
    """
    # Split on '. ', '? ', '! ', or newlines
    raw = re.split(r'(?<=[.?!])\s+|\n+', text.strip())
    return [s.strip() for s in raw if s.strip()]


def _score_severity(sentence_a: str, sentence_b: str) -> str:
    """
    Estimate the legal relevance severity of a changed sentence pair.
    Returns 'HIGH', 'MEDIUM', or 'LOW'.
    """
    combined = (sentence_a + " " + sentence_b).lower()
    words    = set(re.findall(r'\b\w+\b', combined))

    high_hits   = len(words & _HIGH_RELEVANCE_KEYWORDS)
    medium_hits = len(words & _MEDIUM_RELEVANCE_KEYWORDS)

    if high_hits >= 2:
        return "HIGH"
    if high_hits == 1 or medium_hits >= 2:
        return "MEDIUM"
    return "LOW"


def _build_explanation(passage_a: str, passage_b: str, severity: str) -> str:
    """
    Build a factual, non-accusatory explanation of the difference.
    The explanation frames the issue as a question for human review.
    """
    return (
        f"The two statements contain different accounts of the same event or detail. "
        f"Statement A says: \"{passage_a.strip()}\" "
        f"Statement B says: \"{passage_b.strip()}\" "
        f"Estimated legal relevance: {severity}. "
        f"This difference may relate to a factually significant detail "
        f"(such as timing, location, identification, or the nature of an act). "
        f"A human reviewer should determine whether this difference is material, "
        f"whether it can be explained, and what weight, if any, to give it. "
        f"This observation is AI-generated and is NOT a finding of fact or "
        f"a determination of credibility."
    )


def detect_inconsistencies(
    text_a: str,
    text_b: str,
    min_sentence_length: int = 10,
    max_findings: int = 20,
) -> List[Dict]:
    """
    Compare two statement texts and return a list of inconsistency findings.

    Parameters
    ----------
    text_a : str
        Full text of the first statement (e.g. Section 161 BNSS statement).
    text_b : str
        Full text of the second statement (e.g. examination-in-chief).
    min_sentence_length : int
        Ignore sentence pairs shorter than this (avoids noise from
        salutations and headings).
    max_findings : int
        Maximum number of findings to return (caps output for large docs).

    Returns
    -------
    list[dict]  Each dict has keys:
        passage_a   str  — sentence from statement A
        passage_b   str  — sentence from statement B
        explanation str  — AI-generated, non-accusatory explanation
        severity    str  — "LOW" | "MEDIUM" | "HIGH"
        model       str  — always "diff_detector" in Phase 1
    """
    if not text_a or not text_b:
        return []

    sentences_a = _split_sentences(text_a)
    sentences_b = _split_sentences(text_b)

    if not sentences_a or not sentences_b:
        return []

    matcher = difflib.SequenceMatcher(None, sentences_a, sentences_b, autojunk=False)
    opcodes = matcher.get_opcodes()

    findings: List[Dict] = []

    for tag, i1, i2, j1, j2 in opcodes:
        if tag != "replace":
            # "equal" → no inconsistency; "insert"/"delete" → new information,
            # not necessarily inconsistent
            continue

        # Pair up changed sentences; zip stops at the shorter range
        for sent_a, sent_b in zip(sentences_a[i1:i2], sentences_b[j1:j2]):
            # Skip trivially short pairs
            if len(sent_a) < min_sentence_length or len(sent_b) < min_sentence_length:
                continue

            # Skip if the sentences are very similar (ratio > 0.85)
            similarity = difflib.SequenceMatcher(None, sent_a.lower(), sent_b.lower()).ratio()
            if similarity > 0.85:
                continue

            severity    = _score_severity(sent_a, sent_b)
            explanation = _build_explanation(sent_a, sent_b, severity)

            findings.append({
                "passage_a":   sent_a,
                "passage_b":   sent_b,
                "explanation": explanation,
                "severity":    severity,
                "model":       "diff_detector",
            })

            if len(findings) >= max_findings:
                logger.info(
                    "detect_inconsistencies: reached max_findings=%d — truncating.",
                    max_findings,
                )
                return findings

    logger.info(
        "detect_inconsistencies: found %d potential inconsistencies.", len(findings)
    )
    return findings


def compare_statements_summary(text_a: str, text_b: str) -> Dict:
    """
    Return a summary dict suitable for display in the case analysis view.

    Returns
    -------
    dict  {
        total_findings: int,
        high: int,  medium: int,  low: int,
        findings: list[dict],
        note: str,
    }
    """
    findings = detect_inconsistencies(text_a, text_b)

    counts = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for f in findings:
        counts[f.get("severity", "MEDIUM")] += 1

    return {
        "total_findings": len(findings),
        "high":           counts["HIGH"],
        "medium":         counts["MEDIUM"],
        "low":            counts["LOW"],
        "findings":       findings,
        "note": (
            "All inconsistency flags are AI-generated using a text-diff algorithm. "
            "They are NOT findings of fact and do NOT reflect on witness credibility. "
            "A human reviewer must assess each flag individually."
        ),
    }
