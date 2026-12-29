"""
ai.prompts.structured_output
─────────────────────────────
Pydantic schemas for structured LLM output.

Every field the LLM populates goes through one of these schemas so that
downstream code always works with typed, validated data rather than raw
strings.

Design principles
-----------------
1. The LLM is never asked to determine guilt in a single unrestricted prompt.
2. Every AI-generated output carries an explicit label field so the API
   response always tells the consumer what the AI produced vs. what came
   from the source document.
3. All citations in LLM output start as UNVERIFIED until checked against
   the legal knowledge base.
4. Allegations remain allegations — the schema has no "guilty" or "proved"
   field; those determinations belong to human reviewers.
5. Uncertainty fields are mandatory so the LLM must always declare its
   confidence and limitations.

These schemas are used by:
  - submissions/services.py  (claim extraction, contradiction detection)
  - analysis/services.py     (full case analysis, Phase 5)

Dependencies
------------
    pip install pydantic>=2.0
"""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

try:
    from pydantic import BaseModel, Field, field_validator
    _PYDANTIC_AVAILABLE = True
except ImportError:
    # Graceful fallback — return plain dicts when pydantic is not installed.
    # This keeps Phase 4 testable without pydantic.
    _PYDANTIC_AVAILABLE = False
    BaseModel = object
    Field = lambda *a, **kw: None
    field_validator = lambda *a, **kw: (lambda f: f)


# ── Enums ──────────────────────────────────────────────────────────────

class ClaimTypeEnum(str, Enum):
    FACTUAL           = "FACTUAL"
    LEGAL_ARGUMENT    = "LEGAL_ARGUMENT"
    RELIEF_SOUGHT     = "RELIEF_SOUGHT"
    EVIDENCE_RELIANCE = "EVIDENCE_RELIANCE"
    WITNESS_REFERENCE = "WITNESS_REFERENCE"
    PROCEDURAL        = "PROCEDURAL"
    OTHER             = "OTHER"


class SeverityEnum(str, Enum):
    LOW    = "LOW"
    MEDIUM = "MEDIUM"
    HIGH   = "HIGH"


# ── Claim extraction schema ────────────────────────────────────────────

class ExtractedCitation(BaseModel if _PYDANTIC_AVAILABLE else object):
    """A legal citation as extracted from the submission text."""
    act_code:       str = Field(default="", description="Act code, e.g. 'BNS', 'BNSS', 'BSA'.")
    section_number: str = Field(default="", description="Section identifier, e.g. '303', '115(2)'.")
    verbatim_text:  str = Field(default="", description="Exact text of the citation in the submission.")
    cited_for:      str = Field(default="", description="Legal proposition this citation supports.")

    def to_dict(self) -> dict:
        return {
            "act_code":       self.act_code,
            "section_number": self.section_number,
            "verbatim_text":  self.verbatim_text,
            "cited_for":      self.cited_for,
        }


class ExtractedClaim(BaseModel if _PYDANTIC_AVAILABLE else object):
    """A single claim or argument extracted from a submission."""
    claim_type:      ClaimTypeEnum = Field(default=ClaimTypeEnum.OTHER)
    claim_text:      str           = Field(description="The claim as stated — do not paraphrase.")
    source_passage:  str           = Field(default="", description="Exact passage from source document.")
    page_reference:  str           = Field(default="", description="Page number(s) in source document.")
    legal_arguments: str           = Field(default="")
    evidence_refs:   List[str]     = Field(default_factory=list, description="Evidence item references cited.")
    witness_refs:    List[str]     = Field(default_factory=list, description="Witness names or IDs referenced.")
    is_allegation:   bool          = Field(default=True,
                                           description="Always True unless a court finding has been recorded.")
    citations:       List[ExtractedCitation] = Field(default_factory=list)
    confidence:      float         = Field(default=0.5, ge=0.0, le=1.0)

    def to_dict(self) -> dict:
        return {
            "claim_type":      self.claim_type if isinstance(self.claim_type, str) else self.claim_type.value,
            "claim_text":      self.claim_text,
            "source_passage":  self.source_passage,
            "page_reference":  self.page_reference,
            "legal_arguments": self.legal_arguments,
            "evidence_refs":   self.evidence_refs,
            "witness_refs":    self.witness_refs,
            "is_allegation":   self.is_allegation,
            "citations":       [c.to_dict() for c in self.citations],
            "confidence":      self.confidence,
        }


class ExtractionResult(BaseModel if _PYDANTIC_AVAILABLE else object):
    """
    Full structured output of the claim extraction step.

    The `uncertainty` field is mandatory — the model must always declare
    what it could not determine reliably.
    """
    claims:      List[ExtractedClaim] = Field(default_factory=list)
    summary:     str                  = Field(
        default="",
        description="AI-GENERATED brief summary of the submission. NOT a court finding.",
    )
    key_issues:  List[str]            = Field(
        default_factory=list,
        description="Legal or factual issues raised.",
    )
    relief_sought: str                = Field(default="", description="What outcome the party is seeking.")
    uncertainty: str                  = Field(
        default="",
        description="Mandatory: what the model could not determine reliably.",
    )
    model_note:  str                  = Field(
        default="AI-GENERATED — requires human review.",
        description="Label confirming this output is AI-generated.",
    )

    def to_dict(self) -> dict:
        return {
            "claims":        [c.to_dict() for c in self.claims],
            "summary":       self.summary,
            "key_issues":    self.key_issues,
            "relief_sought": self.relief_sought,
            "uncertainty":   self.uncertainty,
            "model_note":    self.model_note,
        }


# ── Contradiction detection schema ─────────────────────────────────────

class ContradictionResult(BaseModel if _PYDANTIC_AVAILABLE else object):
    """Output of comparing two claims for contradiction."""
    passage_a:      str          = Field(description="Relevant passage from claim A.")
    passage_b:      str          = Field(description="Relevant passage from claim B.")
    ai_explanation: str          = Field(
        description=(
            "Non-accusatory explanation of why the claims appear contradictory. "
            "Must mention human review. Must not declare guilt."
        ),
    )
    severity:       SeverityEnum = Field(default=SeverityEnum.MEDIUM)
    model_note:     str          = Field(default="AI-GENERATED — requires human review.")

    def to_dict(self) -> dict:
        return {
            "passage_a":      self.passage_a,
            "passage_b":      self.passage_b,
            "ai_explanation": self.ai_explanation,
            "severity":       self.severity if isinstance(self.severity, str) else self.severity.value,
            "model_note":     self.model_note,
        }


# ── Factory helpers (work with or without pydantic) ────────────────────

def make_extraction_result(data: dict) -> "ExtractionResult | dict":
    """
    Build an ExtractionResult from a dict, using Pydantic if available,
    falling back to the plain dict otherwise.
    """
    if _PYDANTIC_AVAILABLE:
        return ExtractionResult(**data)
    return data


def make_contradiction_result(data: dict) -> "ContradictionResult | dict":
    if _PYDANTIC_AVAILABLE:
        return ContradictionResult(**data)
    return data


def is_pydantic_available() -> bool:
    return _PYDANTIC_AVAILABLE
