"""
ai.extraction.legal_ner
────────────────────────
Named-entity extraction for Indian criminal-case text (FIRs, complaints,
submissions).

Two layers:

1. Rules (always on). Regular expressions for entities with a fixed shape:
   legal provisions ("Section 115(2) BNS"), case numbers and reported
   citations, dates, exhibit and witness references, courts and police
   stations, and people named after a title or a label ("Reported by: ...").
   Rules are precise and need no model.

2. A token-classification model (optional). If NER_MODEL is set, for example
   "dslim/bert-base-NER", it adds PERSON, ORGANIZATION and LOCATION entities
   that the rules cannot see. It is never downloaded unless configured.

Entity labels follow apps.datasets.models.NERLabel.

Nothing here decides guilt, admissibility, or credibility. The output is a
set of suggested spans for a human or a later step to use.
"""

import logging
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

# ── Result type ───────────────────────────────────────────────────────


@dataclass
class Entity:
    label: str
    text: str
    start: int
    end: int
    source: str = "rule"                    # "rule" or "model"
    normalized: Dict = field(default_factory=dict)

    def as_dict(self) -> Dict:
        return {
            "label": self.label, "text": self.text, "start": self.start,
            "end": self.end, "source": self.source, "normalized": self.normalized,
        }


# ── Legal provisions ──────────────────────────────────────────────────

_ACT_NAMES = {
    "bns": "BNS", "bharatiya nyaya sanhita": "BNS",
    "bnss": "BNSS", "bharatiya nagarik suraksha sanhita": "BNSS",
    "bsa": "BSA", "bharatiya sakshya adhiniyam": "BSA",
    "ipc": "IPC", "indian penal code": "IPC",
    "crpc": "CRPC", "cr.p.c": "CRPC", "cr.p.c.": "CRPC", "code of criminal procedure": "CRPC",
    "iea": "IEA", "indian evidence act": "IEA",
}

_ACT = (
    r"(?:Bharatiya\s+Nyaya\s+Sanhita|Bharatiya\s+Nagarik\s+Suraksha\s+Sanhita|"
    r"Bharatiya\s+Sakshya\s+Adhiniyam|Indian\s+Penal\s+Code|Code\s+of\s+Criminal\s+Procedure|"
    r"Indian\s+Evidence\s+Act|BNSS|BNS|BSA|IPC|CrPC|Cr\.P\.C\.?|IEA)(?:,?\s*(?:19|20)\d\d)?"
)
_NUM = r"\d{1,3}[A-Z]?(?:\(\d+\))?(?:\([a-z]\))?"
_NUMLIST = rf"{_NUM}(?:\s*(?:,|and|&|/|or)\s*{_NUM})*"
_SECTION_WORD = r"(?:Sections?|Secs?\.?|S\.|u/s\.?|under\s+Sections?)"

_PROVISION_AFTER = re.compile(
    rf"(?<![A-Za-z]){_SECTION_WORD}\s*(?:\(s\))?\s*[:\-]?\s*(?P<nums>{_NUMLIST})"
    rf"(?:\s*(?:of|,)?\s*(?:the\s+)?(?P<act>{_ACT}))?",
    re.IGNORECASE,
)
_PROVISION_BEFORE = re.compile(
    rf"(?<![A-Za-z])(?P<act>{_ACT})\s*[,:\-]?\s*{_SECTION_WORD}\s*(?P<nums>{_NUMLIST})",
    re.IGNORECASE,
)
_ARTICLE = re.compile(r"(?<![A-Za-z])Articles?\s+(?P<nums>\d{1,3}[A-Z]?(?:\(\d+\))?)(?:\s+of\s+the\s+Constitution)?")
_NUM_PART = re.compile(r"(\d{1,3}[A-Z]?)((?:\([^)]*\))*)")


def _act_code(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    key = re.sub(r"[,\s]*(?:19|20)\d\d$", "", raw.strip().lower())
    key = re.sub(r"\s+", " ", key)
    return _ACT_NAMES.get(key)


def _provision_entities(text: str) -> List[Entity]:
    found: List[Entity] = []
    for pattern in (_PROVISION_AFTER, _PROVISION_BEFORE):
        for m in pattern.finditer(text):
            act = _act_code(m.group("act"))
            for part in _NUM_PART.finditer(m.group("nums")):
                base, sub = part.group(1), part.group(2)
                found.append(Entity(
                    "LEGAL_PROVISION", m.group(0).strip(), m.start(), m.end(),
                    normalized={"act": act, "section": base, "subsection": sub or ""},
                ))
    for m in _ARTICLE.finditer(text):
        found.append(Entity(
            "LEGAL_PROVISION", m.group(0), m.start(), m.end(),
            normalized={"act": "CONSTITUTION", "section": m.group("nums"), "subsection": ""},
        ))
    return found


# ── Case numbers and reported citations ───────────────────────────────

_CASE_NO = re.compile(
    r"\b(?:FIR|F\.I\.R\.?|Crl\.?\s?A\.?|Cr\.?\s?Case|CC|SLP|Bail\s+Appln\.?|Complaint|Case)\s*"
    r"(?:No\.?|Number)\s*[:\-]?\s*(?P<num>[A-Za-z0-9]+(?:[/\-][A-Za-z0-9]+)+)",
    re.IGNORECASE,
)
_REPORTED = re.compile(
    r"(?:\(\d{4}\)\s*\d+\s*SCC\s*\d+|\b\d{4}\s*\(\d+\)\s*SCC\s*\d+|"
    r"\bAIR\s*\d{4}\s*(?:SC|[A-Z][a-z]{1,10})\s*\d+|\b\d{4}\s*SCC\s*OnLine\s*[A-Za-z]+\s*\d+)"
)


def _case_entities(text: str) -> List[Entity]:
    found = []
    for m in _CASE_NO.finditer(text):
        found.append(Entity("CASE_NUMBER", m.group(0).strip(), m.start(), m.end(),
                            normalized={"number": m.group("num")}))
    for m in _REPORTED.finditer(text):
        found.append(Entity("CASE_NUMBER", m.group(0).strip(), m.start(), m.end(),
                            normalized={"citation": re.sub(r"\s+", " ", m.group(0))}))
    return found


# ── Dates ─────────────────────────────────────────────────────────────

_MONTHS = ("january february march april may june july august september october "
           "november december").split()
_MONTH_RE = "|".join(m.capitalize() + r"|" + m[:3].capitalize() + r"\.?" for m in _MONTHS)
_DATE_PATTERNS = [
    re.compile(r"\b(?P<y>(?:19|20)\d\d)-(?P<m>\d{2})-(?P<d>\d{2})\b"),
    re.compile(r"\b(?P<d>\d{1,2})[/.](?P<m>\d{1,2})[/.](?P<y>(?:19|20)\d\d)\b"),
    re.compile(
        rf"\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<mon>{_MONTH_RE})\b,?\s*(?P<y>(?:19|20)\d\d)\b"
    ),
    re.compile(
        rf"\b(?P<mon>{_MONTH_RE})\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?,?\s*(?P<y>(?:19|20)\d\d)\b"
    ),
]


def _month_number(name: str) -> Optional[int]:
    prefix = name.rstrip(".").lower()[:3]
    for i, m in enumerate(_MONTHS, 1):
        if m.startswith(prefix):
            return i
    return None


def _date_entities(text: str) -> List[Entity]:
    found = []
    for pattern in _DATE_PATTERNS:
        for m in pattern.finditer(text):
            g = m.groupdict()
            month = int(g["m"]) if g.get("m") else _month_number(g.get("mon", ""))
            try:
                iso = date(int(g["y"]), month, int(g["d"])).isoformat()
            except (TypeError, ValueError):
                continue  # not a real calendar date
            found.append(Entity("DATE", m.group(0), m.start(), m.end(), normalized={"iso": iso}))
    return found


# ── Evidence and witness references ───────────────────────────────────

_EXHIBIT = re.compile(r"\b(?:Exhibit|Exh\.?|Ex\.)\s*[PDC]W?\s*-?\s*\d+[A-Z]?\b|\bMO\s*-?\s*\d+\b")
_WITNESS_REF = re.compile(r"\b(?:PW|DW|CW)\s*-?\s*\d+\b")


def _reference_entities(text: str) -> List[Entity]:
    found = []
    for m in _EXHIBIT.finditer(text):
        found.append(Entity("EVIDENCE_REFERENCE", m.group(0), m.start(), m.end()))
    for m in _WITNESS_REF.finditer(text):
        found.append(Entity("WITNESS_REFERENCE", m.group(0), m.start(), m.end()))
    return found


# ── Courts, police stations ───────────────────────────────────────────

_ORG = re.compile(
    r"\b(?:(?:[A-Z][A-Za-z]+\s+){1,3}Police\s+Station(?!\s*[:\-])|"
    r"(?:Additional\s+|Principal\s+|Chief\s+)?(?:District\s+and\s+)?Sessions\s+Court|"
    r"(?:Chief\s+Judicial\s+|Judicial\s+|Metropolitan\s+)?Magistrate(?:'s)?\s+Court|"
    r"High\s+Court(?:\s+of\s+[A-Z][a-z]+)?|Supreme\s+Court(?:\s+of\s+India)?|"
    r"District\s+Court|Court\s+of\s+(?:the\s+)?[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+){0,2})"
)


def _org_entities(text: str) -> List[Entity]:
    return [Entity("ORGANIZATION", m.group(0), m.start(), m.end()) for m in _ORG.finditer(text)]


# ── People named after a title or a label ─────────────────────────────

_NAME = r"[A-Z][a-z]+(?:[ \t]+[A-Z][a-z]+){0,2}"
_PERSON_PATTERNS = [
    re.compile(rf"\b(?:Mr|Mrs|Ms|Miss|Smt|Shri|Sri|Dr|Prof|Sub-Inspector|Inspector|ASI|SI|Constable|Const|HC)\.?\s+(?P<name>{_NAME})"),
    re.compile(rf"\b(?:Reported by|Signature of [A-Za-z ]+?|Accused|Complainant|Victim|Witness|Name of [A-Za-z ]+?)\s*[:\-]\s*(?P<name>{_NAME})"),
    re.compile(rf"\bI,\s+(?P<name>{_NAME}),\s+aged\b"),
    re.compile(rf"\bidentified\s+(?:(?:him|her|them|it)\s+)?as\s+(?P<name>{_NAME})"),
    re.compile(rf"\b(?:accused|complainant|victim|petitioner|respondent|deponent|informant)[ \t]+(?P<name>{_NAME})"),
]
_NOT_NAMES = {
    "State", "Court", "Police", "Station", "India", "Sanhita", "Act", "Section", "Synthetic",
    "The", "This", "That", "He", "She", "It", "They", "In", "On", "At", "As", "Whoever",
    "Under", "Is", "Was", "Has", "Had", "Not", "No", "Had", "And", "Or", "For",
}


def _person_entities(text: str) -> List[Entity]:
    found = []
    for pattern in _PERSON_PATTERNS:
        for m in pattern.finditer(text):
            words = [w for w in m.group("name").split() if w not in _NOT_NAMES]
            if not words:
                continue
            name = " ".join(words)
            start = m.start("name")
            found.append(Entity("PERSON", name, start, start + len(name), normalized={"name": name}))
    return found


# ── Optional token-classification model ───────────────────────────────

_MODEL_LABELS = {"PER": "PERSON", "ORG": "ORGANIZATION", "LOC": "LOCATION"}
_pipeline_cache = {}


def _model_entities(text: str, model_name: str) -> List[Entity]:
    if model_name not in _pipeline_cache:
        try:
            from transformers import pipeline
        except ImportError:
            logger.warning("transformers not installed; skipping NER model")
            _pipeline_cache[model_name] = None
        else:
            logger.info("Loading NER model: %s", model_name)
            _pipeline_cache[model_name] = pipeline(
                "token-classification", model=model_name, aggregation_strategy="simple",
            )
    ner = _pipeline_cache[model_name]
    if ner is None:
        return []
    found = []
    # The model reads at most 512 tokens, so feed it ~1,500-character pieces
    for offset in range(0, len(text), 1500):
        piece = text[offset: offset + 1500]
        for r in ner(piece):
            label = _MODEL_LABELS.get(r.get("entity_group", ""))
            if not label or r.get("score", 0) < 0.80:
                continue
            start, end = offset + r["start"], offset + r["end"]
            surface = text[start:end].strip()
            if len(surface) >= 3:
                found.append(Entity(label, surface, start, start + len(surface), source="model",
                                    normalized={"score": round(float(r["score"]), 3)}))
    return found


# ── Public API ────────────────────────────────────────────────────────


def _resolve_overlaps(entities: List[Entity]) -> List[Entity]:
    """
    Keep rule entities over model entities, then longer over shorter, and drop
    entities of the same label that sit inside another. LEGAL_PROVISION entities
    share a span when one phrase cites several sections, so they are kept.
    """
    ranked = sorted(entities, key=lambda e: (e.source != "rule", -(e.end - e.start), e.start))
    kept: List[Entity] = []
    for e in ranked:
        clash = False
        for k in kept:
            overlap = e.start < k.end and k.start < e.end
            if not overlap:
                continue
            same_span = (e.start, e.end) == (k.start, k.end)
            if e.label == "LEGAL_PROVISION" and k.label == "LEGAL_PROVISION" and same_span:
                continue  # several sections cited in one phrase
            clash = True
            break
        if not clash:
            kept.append(e)
    return sorted(kept, key=lambda e: (e.start, e.label))


def extract_entities(text: str, use_model: Optional[bool] = None) -> List[Entity]:
    """
    Extract entities from text.

    use_model : None uses the NER_MODEL setting (off when empty); True or False
                forces the model layer on or off.
    """
    if not text or not text.strip():
        return []
    entities: List[Entity] = []
    entities += _provision_entities(text)
    entities += _case_entities(text)
    entities += _date_entities(text)
    entities += _reference_entities(text)
    entities += _org_entities(text)
    entities += _person_entities(text)

    model_name = ""
    if use_model is not False:
        try:
            from django.conf import settings
            model_name = getattr(settings, "NER_MODEL", "") or ""
        except Exception:
            model_name = ""
    if model_name:
        entities += _model_entities(text, model_name)

    return _resolve_overlaps(entities)


def extract_provisions(text: str) -> List[Dict]:
    """
    Distinct (act, section) pairs cited in the text, for citation checking.
    Provisions with no act are returned with act None.
    """
    seen, out = set(), []
    for e in extract_entities(text, use_model=False):
        if e.label != "LEGAL_PROVISION":
            continue
        key = (e.normalized.get("act"), e.normalized.get("section"))
        if key in seen:
            continue
        seen.add(key)
        out.append({"act": key[0], "section": key[1],
                    "subsection": e.normalized.get("subsection", ""), "text": e.text})
    return out
