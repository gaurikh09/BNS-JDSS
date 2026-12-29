"""
ai.llm.mock_adapter
────────────────────
Deterministic mock LLM adapter for tests and CI.

Behaviour
---------
- `generate()` returns a canned JSON string that always parses correctly.
- `generate_structured()` returns a pre-built dict based on keyword
  detection in the last user message, so tests can verify that different
  prompts produce structurally appropriate responses.
- No model, no network, no GPU required.
- Returned data is clearly labelled "AI-GENERATED — MOCK OUTPUT".

The mock produces realistic-looking claim extraction output so the full
service pipeline (extraction → DB save → contradiction detection) can be
exercised in tests without a real model.
"""

import json
import re
from typing import Any, Dict, List

from .base_adapter import LLMAdapter, Message


class MockAdapter(LLMAdapter):

    @property
    def name(self) -> str:
        return "mock"

    @property
    def model_id(self) -> str:
        return "mock-deterministic-v1"

    # ── Core generate ─────────────────────────────────────────────────

    def generate(
        self,
        messages: List[Message],
        max_tokens: int = 2048,
        temperature: float = 0.1,
        **kwargs: Any,
    ) -> str:
        """Return a JSON string based on the detected prompt type."""
        result = self._route(messages)
        return json.dumps(result, ensure_ascii=False)

    def generate_structured(
        self,
        messages: List[Message],
        max_tokens: int = 2048,
        temperature: float = 0.1,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        return self._route(messages)

    # ── Routing ───────────────────────────────────────────────────────

    def _route(self, messages: List[Message]) -> dict:
        """Detect prompt type from the last user message and return mock data."""
        last_user = next(
            (m["content"] for m in reversed(messages) if m.get("role") == "user"),
            "",
        )
        text_lower = last_user.lower()

        # Full case analysis prompt detection (contains 'agreed_facts' in instructions)
        if "agreed_facts" in text_lower or "executive_summary" in text_lower:
            return self._case_analysis_output(last_user)

        if "contradiction" in text_lower or "compare" in text_lower:
            return self._contradiction_output(last_user)

        if "new_issues" in text_lower or "disputed issues" in text_lower:
            return self._issues_output(last_user)

        # Default: claim extraction
        return self._extraction_output(last_user)

    # ── Mock outputs ───────────────────────────────────────────────────

    def _extraction_output(self, prompt_text: str) -> dict:
        """
        Produce a mock ExtractionResult.
        Detects 'prosecution' or 'defence' in the prompt to tag the party.
        """
        is_prosecution = "prosecution" in prompt_text.lower()
        party_label    = "prosecution" if is_prosecution else "defence"

        # Extract a snippet of the submission text if it appears after 'SUBMISSION TEXT:'
        snippet = ""
        if "SUBMISSION TEXT:" in prompt_text:
            after = prompt_text.split("SUBMISSION TEXT:", 1)[1]
            lines  = [l.strip() for l in after.split("\n") if l.strip() and l.strip() != "---"]
            snippet = lines[0][:200] if lines else ""

        claims = [
            {
                "claim_type":      "FACTUAL",
                "claim_text":      (
                    snippet[:120] if snippet
                    else f"Mock factual claim from {party_label} submission."
                ),
                "source_passage":  snippet[:200] if snippet else "Mock source passage.",
                "page_reference":  "1",
                "legal_arguments": f"Mock legal argument from {party_label}.",
                "evidence_refs":   ["Ex. P-1"] if is_prosecution else ["Ex. D-1"],
                "witness_refs":    [],
                "is_allegation":   True,
                "citations": [
                    {
                        "act_code":       "BNS",
                        "section_number": "303",
                        "verbatim_text":  "Section 303 BNS (Theft)",
                        "cited_for":      "Mock: applicable offence section.",
                    }
                ],
                "confidence": 0.75,
            },
            {
                "claim_type":      "LEGAL_ARGUMENT",
                "claim_text":      f"Mock legal argument: applicable BNS sections support the {party_label}'s position.",
                "source_passage":  "",
                "page_reference":  "2",
                "legal_arguments": "Section 115(2) BNS may apply given the alleged use of force.",
                "evidence_refs":   [],
                "witness_refs":    ["Test Witness"],
                "is_allegation":   True,
                "citations": [
                    {
                        "act_code":       "BNS",
                        "section_number": "115",
                        "verbatim_text":  "Section 115 BNS (Grievous hurt)",
                        "cited_for":      "Mock: force causing injury.",
                    }
                ],
                "confidence": 0.65,
            },
        ]

        return {
            "claims":        claims,
            "summary":       f"AI-GENERATED — MOCK OUTPUT: {party_label.title()} submission raises {len(claims)} claims.",
            "key_issues":    [
                "Whether the accused committed theft as defined under BNS s.303.",
                "Whether grievous hurt was caused under BNS s.115.",
            ],
            "relief_sought": "Conviction under applicable BNS sections." if is_prosecution else "Acquittal of the accused.",
            "uncertainty":   "Mock output — no actual NLP analysis performed.",
            "model_note":    "AI-GENERATED — MOCK OUTPUT — requires human review.",
        }

    def _contradiction_output(self, prompt_text: str) -> dict:
        """Produce a mock ContradictionResult."""
        # Simple keyword check: if claims mention different colours/times → HIGH
        if ("red shirt" in prompt_text.lower() and "blue jacket" in prompt_text.lower()) or \
           ("9:30" in prompt_text and "9:00" in prompt_text):
            severity = "HIGH"
            explanation = (
                "The two claims contain different descriptions of the same detail. "
                "Claim A and Claim B provide accounts that appear materially inconsistent "
                "on a potentially significant fact. "
                "A human reviewer must assess whether this difference is material and how "
                "much weight to give it. This observation is AI-GENERATED — MOCK OUTPUT "
                "and is NOT a finding of fact."
            )
            passage_a = "9:30 PM / red shirt"
            passage_b = "9:00 PM / blue jacket"
        else:
            severity    = "LOW"
            explanation = (
                "No material contradiction detected in mock analysis. "
                "AI-GENERATED — MOCK OUTPUT — requires human review."
            )
            passage_a = ""
            passage_b = ""

        return {
            "passage_a":      passage_a,
            "passage_b":      passage_b,
            "ai_explanation": explanation,
            "severity":       severity,
            "model_note":     "AI-GENERATED — MOCK OUTPUT — requires human review.",
        }

    def _issues_output(self, prompt_text: str) -> dict:
        return {
            "new_issues": [
                {
                    "issue_type":             "FACTUAL",
                    "description":            "Whether the accused was at the scene at the alleged time.",
                    "prosecution_position":   "Mock: prosecution asserts accused was present.",
                    "defence_position":       "Mock: defence disputes presence at alleged time.",
                    "ai_identified":          True,
                },
                {
                    "issue_type":             "LEGAL",
                    "description":            "Whether the act amounts to robbery under BNS s.309 or theft under s.303.",
                    "prosecution_position":   "Mock: prosecution relies on s.309 (robbery).",
                    "defence_position":       "Mock: defence argues at most s.303 (theft) applies.",
                    "ai_identified":          True,
                },
            ],
            "uncertainty": "Mock output — no actual NLP performed.",
            "model_note":  "AI-GENERATED — MOCK OUTPUT — requires human review.",
        }

    def _case_analysis_output(self, prompt_text: str) -> dict:
        """
        Produce a mock full case analysis result.
        Returns all required top-level keys so the saving pipeline works
        without a real LLM.  All output is clearly labelled MOCK.
        """
        # Try to detect stage from prompt
        stage = "Unknown Stage"
        for candidate in ("CHARGE_FRAMING", "TRIAL", "BAIL_HEARING",
                          "INVESTIGATION", "JUDGMENT", "COGNIZANCE"):
            if candidate in prompt_text:
                stage = candidate
                break

        return {
            "agreed_facts": [
                {
                    "heading":               "Occurrence of the incident",
                    "content":               (
                        "MOCK — Both parties appear to accept that an incident "
                        "occurred on the alleged date at the alleged location. "
                        "The nature and details of the incident are disputed."
                    ),
                    "prosecution_position":  "Mock: prosecution asserts theft and assault occurred.",
                    "defence_position":      "Mock: defence disputes the specific acts alleged.",
                    "section_refs":          [],
                    "confidence":            0.6,
                }
            ],
            "disputed_facts": [
                {
                    "heading":               "Identity of the accused",
                    "content":               (
                        "MOCK — The identification of the accused at the scene is disputed. "
                        "The complainant identified the accused; the defence disputes the "
                        "reliability of this identification."
                    ),
                    "prosecution_position":  "Mock: accused identified by complainant and IO.",
                    "defence_position":      "Mock: identification is unreliable; no TI parade.",
                    "section_refs":          [],
                    "confidence":            0.55,
                },
                {
                    "heading":               "Whether injuries amount to grievous hurt",
                    "content":               (
                        "MOCK — Whether the injuries sustained (wrist sprain, knee abrasion) "
                        "fall within the definition of grievous hurt under Section 116 BNS "
                        "is disputed."
                    ),
                    "prosecution_position":  "Mock: injuries constitute grievous hurt.",
                    "defence_position":      "Mock: injuries are simple hurt at most under s.114 BNS.",
                    "section_refs":          ["Section 116, Bharatiya Nyaya Sanhita (2023)"],
                    "confidence":            0.6,
                },
            ],
            "evidence_links": [
                {
                    "heading":    "Handbag recovery (Ex. P-1)",
                    "content":    (
                        "MOCK — The handbag was recovered from the accused at the time of "
                        "arrest. This is potentially relevant to establishing possession. "
                        "However, recovery alone does not establish the full elements of "
                        "the offence and its admissibility is subject to procedural compliance."
                    ),
                    "section_refs": [],
                    "confidence":  0.7,
                },
            ],
            "legal_ingredients": [
                {
                    "heading":    "Theft — Section 303 BNS",
                    "content":    (
                        "MOCK — For Section 303 BNS the prosecution must establish: "
                        "(1) dishonest intention to take movable property; "
                        "(2) the property was in possession of another person; "
                        "(3) taken without consent; "
                        "(4) the accused moved the property. "
                        "All elements must be proved beyond reasonable doubt."
                    ),
                    "section_refs": ["Section 303, Bharatiya Nyaya Sanhita (2023)"],
                    "confidence":  0.8,
                },
                {
                    "heading":    "Voluntarily causing grievous hurt — Section 115 BNS",
                    "content":    (
                        "MOCK — For Section 115(2) BNS the prosecution must establish: "
                        "(1) voluntary act; (2) causing grievous hurt; "
                        "(3) the hurt falls within the categories in Section 116 BNS; "
                        "(4) for sub-section (2): use of instrument causing permanent or "
                        "partial damage. Sub-section (2) requires a higher threshold than (1)."
                    ),
                    "section_refs": [
                        "Section 115, Bharatiya Nyaya Sanhita (2023)",
                        "Section 116, Bharatiya Nyaya Sanhita (2023)",
                    ],
                    "confidence":  0.75,
                },
            ],
            "exceptions": [
                {
                    "heading":    "Right of private defence",
                    "content":    (
                        "MOCK — The general exceptions chapter of BNS includes provisions "
                        "for private defence. Whether any exception applies on the facts "
                        "of this case is a matter for the court. "
                        "No factual basis for an exception has been established on the "
                        "current record."
                    ),
                    "section_refs": [],
                    "confidence":  0.4,
                },
            ],
            "procedural_questions": [
                "MOCK — Has the identification parade, if any, been disclosed to the defence?",
                "MOCK — Has the medical examination of the accused been placed on record?",
                "MOCK — Has the chain of custody for Ex. P-1 through P-4 been properly established?",
            ],
            "legal_authorities": [
                {
                    "heading":    "Section 303 BNS (Theft) — retrieved provision",
                    "content":    (
                        "MOCK — Section 303 BNS defines theft and prescribes punishment "
                        "of rigorous imprisonment not less than one year up to three years "
                        "and fine. Retrieved from the legal knowledge base."
                    ),
                    "section_refs": ["Section 303, Bharatiya Nyaya Sanhita (2023)"],
                    "confidence":  0.85,
                },
            ],
            "counterarguments": [
                {
                    "heading":               "On the robbery charge",
                    "content":               (
                        "MOCK — The prosecution contends that force was used in furtherance "
                        "of the theft making it robbery under s.309/310. "
                        "The defence contends the causal link between force and theft has "
                        "not been established to the required standard."
                    ),
                    "prosecution_position":  "Mock: force was used to commit/complete the theft.",
                    "defence_position":      "Mock: no evidence that force was used for purpose of theft.",
                    "confidence":            0.6,
                },
            ],
            "missing_information_items": [
                "MOCK — CCTV footage from the scene (if available) has not been referenced.",
                "MOCK — Details of any identification parade have not been disclosed.",
                "MOCK — Forensic examination of the mobile phone (Ex. P-3) has not been recorded.",
            ],
            "uncertainty_items": [
                "MOCK — This is a deterministic mock output with no real NLP analysis.",
                "MOCK — All findings require verification by a qualified legal professional.",
                "MOCK — No real legal reasoning has been performed.",
            ],
            "executive_summary": (
                f"AI-GENERATED DECISION SUPPORT — MOCK OUTPUT. "
                f"This analysis covers the {stage} stage of a criminal case under BNS/BNSS/BSA "
                f"(2023). The principal contested issues are: (1) identification of the accused; "
                f"(2) whether the injuries amount to grievous hurt under Section 116 BNS; "
                f"(3) whether the elements of robbery (Section 309 BNS) are established or "
                f"whether theft (Section 303 BNS) alone is made out. "
                f"This output is entirely mock — a real LLM must be configured for actual analysis. "
                f"This document is NOT a court finding or judicial determination."
            ),
            "key_questions": [
                "MOCK — Was an identification parade conducted and, if so, what was its result?",
                "MOCK — Do the injuries recorded in Ex. P-4 fall within the categories of "
                "grievous hurt enumerated in Section 116 BNS?",
                "MOCK — Is there evidence establishing that force was used for the specific "
                "purpose of committing or completing the alleged theft?",
                "MOCK — What is the status of the Rs. 1,200/- that was not recovered?",
            ],
            "missing_information": (
                "MOCK — The following information was not available or not found in the "
                "current case record: CCTV evidence, identification parade details, "
                "forensic examination of the mobile phone, details of any prior antecedents "
                "of the accused."
            ),
            "uncertainty": (
                "MOCK — This output was produced by the deterministic mock adapter and "
                "contains NO real legal analysis. All findings, citations, and assessments "
                "are synthetic placeholders. A qualified legal professional must review "
                "and verify every item before any reliance is placed on this output. "
                "This tool is an educational prototype and is NOT suitable for use in "
                "actual legal proceedings."
            ),
            "model_note": "AI-GENERATED — MOCK OUTPUT — requires human review.",
        }
