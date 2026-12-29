"""
apps.submissions.services
──────────────────────────
Business logic layer for the submission analysis pipeline.

Pipeline for each new submission
---------------------------------
1. extract_text_from_submission()  — get submission text from linked doc
2. extract_claims()                — LLM → structured claims + citations
3. save_claims()                   — persist Claim rows
4. verify_citations()              — check each citation against KB
5. update_disputed_issues()        — create/update DisputedIssue rows
6. detect_contradictions()         — compare with earlier submissions
7. mark_submission_done()          — set extraction_done + timestamp

Every step is fault-tolerant: a failure in one step is logged and the
pipeline continues so partial results are always saved.

Symmetrical analysis
--------------------
detect_contradictions() compares the new submission against ALL earlier
submissions, regardless of party.  Prosecution and defence receive the
same depth — the same comparison logic runs for both directions.

Allegation handling
-------------------
All claims extracted by the AI start with is_allegation=True.
Nothing in this service ever sets is_allegation=False.  Only a human
reviewer recording an actual court finding may do that.
"""

import logging
from datetime import timezone as _tz
from typing import Any, Dict, List, Optional, Tuple

from django.utils import timezone

logger = logging.getLogger(__name__)


# ── Public entry point ─────────────────────────────────────────────────

def analyse_submission(
    submission,  # apps.submissions.models.Submission
    force: bool = False,
) -> Dict[str, Any]:
    """
    Run the full analysis pipeline for a Submission.

    Parameters
    ----------
    submission : Submission
        The Submission instance to analyse.
    force : bool
        Re-run even if extraction_done is already True.

    Returns
    -------
    dict  { claims_found, citations_found, contradictions_found, errors[] }
    """
    from .models import Submission

    if submission.extraction_done and not force:
        return {"message": "Already analysed. Use force=True to re-run."}

    results = {
        "claims_found":        0,
        "citations_found":     0,
        "contradictions_found": 0,
        "issues_updated":      0,
        "errors":              [],
    }

    # ── Step 1: get submission text ────────────────────────────────────
    text = _get_submission_text(submission)
    if not text.strip():
        results["errors"].append("No text found for submission — skipping extraction.")
        return results

    # Rule-based prompt-injection scan; a warning, the text is not changed
    try:
        from ai.extraction.injection_detector import injection_summary
        inj = injection_summary(text)
        if inj["suspected"]:
            results["injection_warning"] = inj
            logger.warning("Possible prompt injection in submission %s: %d hit(s)",
                           submission.id, inj["hit_count"])
    except Exception as exc:
        logger.warning("Injection scan failed for %s: %s", submission.id, exc)

    # ── Step 2: LLM claim extraction ──────────────────────────────────
    try:
        raw = _llm_extract_claims(submission, text)
    except Exception as exc:
        logger.exception("Claim extraction LLM call failed for %s", submission.id)
        results["errors"].append(f"LLM extraction failed: {exc}")
        raw = {}

    # Hindi input: remember the language and a warning for the claims list
    lang = raw.pop("_language", "en") if isinstance(raw, dict) else "en"
    check = raw.pop("hindi_check", None) if isinstance(raw, dict) else None
    results["language"] = lang
    if lang == "hi":
        warning = HINDI_WARNING_RELIABLE if (check and check.get("reliable")) else HINDI_WARNING_UNRELIABLE
        results["hindi_check"] = check
        results["warning"] = warning
        Submission.objects.filter(id=submission.id).update(input_language="hi", extraction_warning=warning)
    else:
        Submission.objects.filter(id=submission.id).update(input_language="en", extraction_warning="")

    # ── Step 3: save claims ───────────────────────────────────────────
    # A forced re-run replaces the earlier machine output instead of adding
    # a second copy. Old rows are marked superseded, not deleted, so flags
    # and reviewer records that point at them stay valid. Claims a human
    # verified are kept. Nothing is superseded if the new run found no claims.
    if force and raw.get("claims"):
        try:
            n_old = _supersede_previous_output(submission)
            if n_old:
                results["superseded"] = n_old
        except Exception as exc:
            logger.exception("Superseding old claims failed for %s", submission.id)
            results["errors"].append(f"Superseding old claims failed: {exc}")

    claims_saved = []
    try:
        claims_saved = _save_claims(submission, raw.get("claims", []))
        results["claims_found"] = len(claims_saved)
        # Save AI summary back to submission
        ai_summary = raw.get("summary", "")
        if ai_summary:
            Submission.objects.filter(id=submission.id).update(ai_summary=ai_summary)
    except Exception as exc:
        logger.exception("Saving claims failed for %s", submission.id)
        results["errors"].append(f"Save claims failed: {exc}")

    # ── Step 4: verify citations ──────────────────────────────────────
    try:
        n_citations = _verify_and_save_citations(submission, claims_saved, raw.get("claims", []))
        results["citations_found"] = n_citations
    except Exception as exc:
        logger.exception("Citation verification failed for %s", submission.id)
        results["errors"].append(f"Citation verification failed: {exc}")

    # ── Step 5: update disputed issues ────────────────────────────────
    try:
        n_issues = _update_disputed_issues(submission, raw)
        results["issues_updated"] = n_issues
    except Exception as exc:
        logger.exception("Disputed issues update failed for %s", submission.id)
        results["errors"].append(f"Disputed issues update failed: {exc}")

    # ── Step 6: contradiction detection ───────────────────────────────
    try:
        n_contradictions = _detect_contradictions(submission, claims_saved)
        results["contradictions_found"] = n_contradictions
    except Exception as exc:
        logger.exception("Contradiction detection failed for %s", submission.id)
        results["errors"].append(f"Contradiction detection failed: {exc}")

    # ── Step 7: mark done ─────────────────────────────────────────────
    _mark_done(submission)

    return results


# ── Step implementations ───────────────────────────────────────────────

def _get_submission_text(submission) -> str:
    """
    Return the text to analyse.

    Priority:
    1. Text extracted from the linked CaseDocument (all pages joined).
    2. The submission's own `summary` field (human-written fallback).
    3. Empty string — caller will log and skip.
    """
    if submission.document_id:
        try:
            from apps.documents.models import DocumentPage
            pages = DocumentPage.objects.filter(
                document_id=submission.document_id
            ).order_by("page_number")
            text = "\n\n".join(p.raw_text for p in pages if p.raw_text.strip())
            if text.strip():
                return text
        except Exception as exc:
            logger.warning("Could not read document pages for submission %s: %s",
                           submission.id, exc)

    # Fallback: use human summary or title
    fallback = submission.summary or submission.title or ""
    if fallback:
        logger.info("No document text for submission %s — using summary/title.", submission.id)
    return fallback


HINDI_WARNING_RELIABLE = (
    "Hindi input detected. Claims were extracted from the Hindi text and are not verified; "
    "check each one against the original passage. The English glosses are AI translations "
    "and were wrong in 4 of 6 test cases; use the Hindi text."
)
HINDI_WARNING_UNRELIABLE = (
    "Hindi input detected. Many extracted claims could not be matched to the original Hindi "
    "text, so this extraction is unreliable. Read the original text and re-enter claims by hand if needed."
)


def _llm_extract_claims_hi(submission, text: str) -> dict:
    """Claim extraction for Hindi text: Hindi prompt first, English-gloss fallback.

    Every claim is checked against the source text (ai.extraction.hindi_claims).
    If the first attempt returns nothing usable or fewer than RELIABLE_SHARE of
    its claims can be found in the text, the English-gloss prompt (claim in
    English, source passage copied in Hindi) is tried and the better result is
    kept."""
    from django.conf import settings
    from ai.extraction.hindi_claims import check_hindi_claims
    from ai.llm.base_adapter import get_adapter
    from ai.prompts.templates import claim_extraction_prompt_hi
    case = submission.case
    summary = (f"{case.title}. Stage: {case.get_stage_display()}. "
               f"Incident: {case.incident_summary[:200] if case.incident_summary else 'Not provided.'}")
    adapter = get_adapter()
    max_tokens = int(getattr(settings, "LLM_EXTRACTION_MAX_TOKENS", 4096))

    def attempt(gloss_mode: bool) -> dict:
        msgs = claim_extraction_prompt_hi(
            submission_text=text, party=submission.party, case_stage=case.stage,
            case_summary=summary, max_claims=20, english_only_gloss=gloss_mode)
        raw = adapter.generate_structured(msgs, max_tokens=max_tokens) or {}
        return check_hindi_claims(raw, text, english_gloss_mode=gloss_mode)

    best = attempt(False)
    if not best["hindi_check"]["reliable"]:
        logger.info("Hindi extraction unreliable for %s (%s); trying English-gloss fallback",
                    submission.id, best["hindi_check"])
        second = attempt(True)
        if (second["hindi_check"]["verified"], second["hindi_check"]["claims"]) > \
                (best["hindi_check"]["verified"], best["hindi_check"]["claims"]):
            best = second
    _fill_missing_glosses(adapter, best, max_tokens)
    best["_language"] = "hi"
    return best


def _fill_missing_glosses(adapter, raw: dict, max_tokens: int) -> None:
    """The model often leaves claim_text_en empty. Ask once for English glosses
    of the Hindi claims that have none. Glosses are labelled unverified in the
    UI; a reply in Devanagari or with the wrong length is ignored."""
    import re
    from ai.prompts.templates import gloss_prompt
    todo = [c for c in raw.get("claims", [])
            if c.get("language") == "hi" and not (c.get("claim_text_en") or "").strip()]
    if not todo:
        return
    try:
        reply = adapter.generate_structured(gloss_prompt([c["claim_text"] for c in todo]),
                                            max_tokens=min(max_tokens, 2048)) or {}
    except Exception as exc:
        logger.warning("Gloss request failed: %s", exc)
        return
    glosses = reply.get("glosses")
    if not isinstance(glosses, list) or len(glosses) != len(todo):
        logger.info("Gloss reply ignored (expected %d items)", len(todo))
        return
    for c, g in zip(todo, glosses):
        g = str(g or "").strip()
        if g and not re.search(r"[\u0900-\u097F]", g):
            c["claim_text_en"] = g[:2000]


def _llm_extract_claims(submission, text: str) -> dict:
    """Call the LLM to extract claims from the submission text."""
    from ai.extraction.language import is_hindi
    from ai.llm.base_adapter import get_adapter
    from ai.prompts.templates import claim_extraction_prompt, truncate_for_context
    if is_hindi(text):
        return _llm_extract_claims_hi(submission, text)

    case_summary = (
        f"{submission.case.title}. "
        f"Stage: {submission.case.get_stage_display()}. "
        f"Incident: {submission.case.incident_summary[:200] if submission.case.incident_summary else 'Not provided.'}"
    )

    messages = claim_extraction_prompt(
        submission_text = truncate_for_context(text, max_chars=6000),
        party           = submission.party,
        case_stage      = submission.case.stage,
        case_summary    = case_summary,
        max_claims      = 20,
    )

    from django.conf import settings

    adapter = get_adapter()
    logger.info("Running claim extraction via %s for submission %s", adapter.name, submission.id)
    # Up to 20 claims with source passages need more than the 2,048-token default
    result  = adapter.generate_structured(
        messages, max_tokens=int(getattr(settings, "LLM_EXTRACTION_MAX_TOKENS", 4096)),
    )
    return result


RULE_BASED_CITED_FOR = "Named in the submission text (rule-based extraction)."


def _supersede_previous_output(submission) -> Dict[str, int]:
    """Mark the earlier AI claims and machine citations of a submission as
    superseded. Returns counts; returns {} when nothing was changed."""
    from django.db.models import Q
    from .models import Claim, LegalCitation

    now = timezone.now()
    n_claims = Claim.objects.filter(
        submission=submission, ai_extracted=True, human_verified=False,
    ).update(superseded_at=now)
    n_cits = LegalCitation.objects.filter(submission=submission).filter(
        Q(ai_extracted=True) | Q(cited_for=RULE_BASED_CITED_FOR)
    ).update(superseded_at=now)
    if not (n_claims or n_cits):
        return {}
    logger.info("Superseded %d claims and %d citations of submission %s",
                n_claims, n_cits, submission.id)
    return {"claims": n_claims, "citations": n_cits}


def _save_claims(submission, claims_data: List[dict]):
    """Persist extracted claims to the DB. Returns list of saved Claim objects."""
    from .models import Claim, ClaimType

    saved = []
    valid_types = {c[0] for c in ClaimType.choices}
    seen_texts = set()   # the model sometimes repeats a claim word for word

    for item in claims_data:
        if isinstance(item, str):  # some models return bare strings
            item = {"claim_text": item}
        if not isinstance(item, dict):
            continue
        ctype = str(item.get("claim_type") or "OTHER").upper()
        if ctype not in valid_types:
            ctype = "OTHER"

        claim_text = (item.get("claim_text") or "").strip()
        if not claim_text:
            continue
        text_key = " ".join(claim_text.lower().split())
        if text_key in seen_texts:
            continue
        seen_texts.add(text_key)

        legal_args = item.get("legal_arguments") or ""
        if isinstance(legal_args, list):  # some models return a list of strings
            legal_args = "\n".join(str(a) for a in legal_args if a)

        claim = Claim.objects.create(
            submission      = submission,
            claim_type      = ctype,
            claim_text      = claim_text,
            source_passage  = str(item.get("source_passage") or "")[:2000],
            page_reference  = str(item.get("page_reference") or "")[:50],
            legal_arguments = legal_args,
            evidence_refs   = item.get("evidence_refs") or [],
            witness_refs    = item.get("witness_refs")   or [],
            is_allegation   = True,          # always True — only court findings can change this
            ai_extracted    = True,
            ai_confidence   = _clamp(item.get("confidence")),
            language        = str(item.get("language") or "en")[:5],
            claim_text_en   = str(item.get("claim_text_en") or "")[:2000],
            span_verified   = item.get("span_verified"),
        )
        saved.append((claim, item))

    logger.info("Saved %d claims for submission %s", len(saved), submission.id)
    return saved  # list of (Claim, raw_dict) tuples


def _clamp(val) -> Optional[float]:
    if val is None:
        return None
    try:
        return max(0.0, min(1.0, float(val)))
    except (TypeError, ValueError):
        return None


def _base_section_number(sec_num: str) -> str:
    """'115(2)(a)' -> '115'. The knowledge base is keyed by the plain number."""
    import re
    m = re.match(r"\s*(\d{1,3}[A-Z]?)", sec_num or "")
    return m.group(1) if m else (sec_num or "").strip()


def _find_section(act_code: str, sec_num: str):
    """
    Look a cited section up in the knowledge base. A citation such as
    "115(2)" names a sub-section, so fall back to the section "115".
    """
    from apps.legal_sources.models import Section

    qs = Section.objects.filter(act__code=act_code).select_related("act")
    section = qs.filter(section_number=sec_num).first()
    if section is None:
        base = _base_section_number(sec_num)
        if base and base != sec_num:
            section = qs.filter(section_number=base).first()
    return section


def _normalise_citations(citations) -> List[dict]:
    """
    Models return citations as dicts ({act_code, section_number, ...}) or as
    plain strings ("Section 303 BNS"). Turn strings into dicts with the
    rule-based parser so they are checked rather than crashing the step.
    """
    from ai.extraction.legal_ner import extract_provisions

    if isinstance(citations, (str, dict)):
        citations = [citations]
    out = []
    for cit in citations or []:
        if isinstance(cit, dict):
            out.append(cit)
        elif isinstance(cit, str) and cit.strip():
            for p in extract_provisions(cit):
                out.append({"act_code": p["act"] or "", "section_number": p["section"] + (p["subsection"] or ""),
                            "verbatim_text": cit.strip(), "cited_for": ""})
    return out


def _verify_and_save_citations(submission, claims_saved: list, claims_data: List[dict]) -> int:
    """
    Create LegalCitation records and verify each against the KB.
    Citations the LLM reported are saved first. Provisions that a rule-based
    scan of the submission text finds, and the LLM did not report, are added
    after them, so a missed or empty LLM answer does not hide a citation.
    Returns total citation count.
    """
    from .models import LegalCitation, CitationVerificationStatus
    from apps.legal_sources.models import Section

    seen_pairs = set()

    # Map each raw claim dict to its saved Claim. Keyed by object identity,
    # not list position, because _save_claims skips empty and repeated items.
    claim_map = {id(raw_item): claim for claim, raw_item in claims_saved}
    total = 0

    for item in claims_data:
        claim_obj = claim_map.get(id(item))
        if not isinstance(item, dict):
            continue
        for cit in _normalise_citations(item.get("citations", [])):
            act_code  = str(cit.get("act_code")       or "").upper().strip()
            sec_num   = str(cit.get("section_number")  or "").strip()
            verbatim  = str(cit.get("verbatim_text")   or "").strip()
            cited_for = str(cit.get("cited_for")       or "").strip()

            if not act_code and not sec_num:
                continue

            seen_pairs.add((act_code, _base_section_number(sec_num)))

            # Verify against KB
            vstatus  = CitationVerificationStatus.UNVERIFIED
            verified = None

            if act_code and sec_num:
                try:
                    section = _find_section(act_code, sec_num)

                    if section is None:
                        vstatus = CitationVerificationStatus.NOT_FOUND
                    else:
                        # Check if verbatim text appears in the KB text
                        if verbatim and len(verbatim) > 20:
                            if verbatim[:100] in section.statutory_text:
                                vstatus = CitationVerificationStatus.VERIFIED_MATCH
                            else:
                                vstatus = CitationVerificationStatus.MISMATCH
                        else:
                            vstatus = CitationVerificationStatus.VERIFIED_EXISTS
                        verified = section
                except Exception as exc:
                    logger.warning("KB lookup error for %s s.%s: %s", act_code, sec_num, exc)
                    vstatus = CitationVerificationStatus.UNVERIFIED

            LegalCitation.objects.create(
                submission          = submission,
                claim               = claim_obj,
                act_code            = act_code,
                section_number      = sec_num,
                verbatim_text       = verbatim,
                cited_for           = cited_for,
                verification_status = vstatus,
                verified_section    = verified,
                ai_extracted        = True,
            )
            total += 1

    total += _save_rule_based_citations(submission, seen_pairs)

    logger.info("Saved %d citations for submission %s", total, submission.id)
    return total


def _save_rule_based_citations(submission, seen_pairs: set) -> int:
    """
    Save provisions named in the submission text that the LLM did not report.
    Only BNS, BNSS and BSA can be checked against the knowledge base, so
    citations of other Acts (IPC, CrPC, the Constitution) are not added here.
    """
    from ai.extraction.legal_ner import extract_provisions
    from .models import LegalCitation, CitationVerificationStatus

    try:
        provisions = extract_provisions(_get_submission_text(submission))
    except Exception as exc:
        logger.warning("Rule-based citation scan failed for %s: %s", submission.id, exc)
        return 0

    added = 0
    for p in provisions:
        act_code = p["act"]
        if act_code not in ("BNS", "BNSS", "BSA"):
            continue
        key = (act_code, p["section"])
        if key in seen_pairs:
            continue
        seen_pairs.add(key)

        section = _find_section(act_code, p["section"])
        LegalCitation.objects.create(
            submission          = submission,
            act_code            = act_code,
            section_number      = p["section"] + (p["subsection"] or ""),
            verbatim_text       = p["text"],
            cited_for           = RULE_BASED_CITED_FOR,
            verification_status = (
                CitationVerificationStatus.VERIFIED_EXISTS if section
                else CitationVerificationStatus.NOT_FOUND
            ),
            verified_section    = section,
            ai_extracted        = False,
        )
        added += 1
    return added


def _update_disputed_issues(submission, raw: dict) -> int:
    """
    Create new DisputedIssue rows for any new issues identified.
    Never modifies existing issues — always creates new rows.
    Returns count of new issues created.
    """
    from apps.cases.models import DisputedIssue, IssueType

    key_issues = raw.get("key_issues", [])
    if not key_issues:
        return 0

    valid_types = {t[0] for t in IssueType.choices}
    created = 0

    for issue_text in key_issues:
        issue_text = issue_text.strip()
        if not issue_text:
            continue

        # Avoid duplicating issues with identical descriptions
        already = DisputedIssue.objects.filter(
            case=submission.case,
            description=issue_text,
        ).exists()
        if already:
            continue

        DisputedIssue.objects.create(
            case              = submission.case,
            issue_type        = "MIXED",
            description       = issue_text,
            prosecution_position = "" if submission.party != "PROSECUTION" else raw.get("relief_sought", ""),
            defence_position     = "" if submission.party != "DEFENCE"     else raw.get("relief_sought", ""),
            ai_identified     = True,
        )
        created += 1

    logger.info("Created %d new disputed issues for case %s", created, submission.case_id)
    return created


CONTRADICTION_LABELS = {
    "DIRECT_CONTRADICTION", "POSSIBLE_INCONSISTENCY", "CONSISTENT",
    "DIFFERENT_CONTEXT", "INSUFFICIENT_INFORMATION",
}
FLAG_LABELS = {"DIRECT_CONTRADICTION", "POSSIBLE_INCONSISTENCY"}


_DENIAL_RX = None


def is_general_denial(text: str) -> bool:
    """
    True for a short blanket denial with no specific facts, e.g.
    "The accused denies all allegations" or "The accused does not dispute
    presence at the location but denies the alleged act".
    A denial that names a time, date, number or place detail is specific
    and can contradict a fact, so it returns False.
    """
    import re
    global _DENIAL_RX
    if _DENIAL_RX is None:
        _DENIAL_RX = (
            re.compile(
                r"\b(denies|deny|denied|refutes?|disputes?)\b[^.]{0,40}\b(all|the|each|every|any)\b"
                r"[^.]{0,30}\b(allegations?|charges?|alleged\s+(act|offence|incident)|accusations?|case)\b"
                r"|\bfalsely\s+implicated\b|\bpleads?\s+not\s+guilty\b|\bis\s+innocent\b",
                re.IGNORECASE),
            re.compile(
                r"\d|\b(hours?|a\.?m\.?|p\.?m\.?|o'clock|morning|evening|night|street|road|market|"
                r"house|station|knife|phone|wallet|cash|injur\w*|alibi|another\s+city)\b",
                re.IGNORECASE),
        )
    denial_rx, detail_rx = _DENIAL_RX
    t = (text or "").strip()
    if not t or len(t.split()) > 30:
        return False
    return bool(denial_rx.search(t)) and not detail_rx.search(t)


def judge_claim_pair(claim_a, claim_b, case, adapter) -> Dict[str, Any]:
    """
    Ask the LLM how two claims relate. Returns
    {label, is_contradiction, passage_a, passage_b, explanation, severity}.

    A response without a valid "relationship" label (older prompt, mock
    adapter) falls back to the old rule: passages present and no
    "no material contradiction" note.
    """
    from .models import ContradictionSeverity
    from ai.prompts.templates import contradiction_detection_prompt

    # A bare denial ("the accused denies all allegations") disputes the case
    # as a whole; it is a disputed issue, not a contradiction with any single
    # fact. The prompt says so, but the model still flagged such pairs, so
    # the rule is applied here without calling the model.
    for denial, other in ((claim_a, claim_b), (claim_b, claim_a)):
        if is_general_denial(denial.claim_text):
            return {
                "label": "DIFFERENT_CONTEXT", "is_contradiction": False,
                "passage_a": "", "passage_b": "", "severity": "LOW",
                "explanation": ("RULE-BASED: one claim is a general denial with no specific "
                                "facts, so it is a disputed issue rather than a contradiction "
                                "of the other claim."),
            }

    messages = contradiction_detection_prompt(
        claim_a_text  = claim_a.claim_text,
        claim_a_party = claim_a.submission.party,
        claim_b_text  = claim_b.claim_text,
        claim_b_party = claim_b.submission.party,
        case_context  = case.incident_summary or "",
    )
    result = adapter.generate_structured(messages) or {}
    passage_a = str(result.get("passage_a") or "")
    passage_b = str(result.get("passage_b") or "")
    expl      = str(result.get("ai_explanation") or "")
    label     = str(result.get("relationship") or "").upper().strip()

    if label in CONTRADICTION_LABELS:
        is_contradiction = label in FLAG_LABELS
    else:
        is_contradiction = bool(passage_a or passage_b) and "no material contradiction" not in expl.lower()
        label = "POSSIBLE_INCONSISTENCY" if is_contradiction else "INSUFFICIENT_INFORMATION"

    severity = str(result.get("severity") or "MEDIUM").upper()
    if severity not in {s[0] for s in ContradictionSeverity.choices}:
        severity = "MEDIUM"
    return {"label": label, "is_contradiction": is_contradiction, "passage_a": passage_a,
            "passage_b": passage_b, "explanation": expl, "severity": severity}


def _example_exists(case, claim_a, claim_b) -> bool:
    from apps.datasets.models import ContradictionExample
    texts = (claim_a.claim_text, claim_b.claim_text)
    return ContradictionExample.objects.filter(
        case_id=case.id, text_a__in=texts, text_b__in=texts,
    ).exists()


def record_contradiction_example(case, claim_a, claim_b, verdict) -> None:
    """
    Save a judged pair to the Contradiction Examples dataset as an
    AI-generated, unreviewed example, so a person can confirm or correct the
    label. Pairs judged not contradictory are kept too: the dataset needs
    negatives to measure false alarms.
    """
    from apps.datasets.models import ContradictionExample

    if _example_exists(case, claim_a, claim_b):
        return
    ContradictionExample.objects.create(
        case_id            = case.id,
        text_a             = claim_a.claim_text,
        text_b             = claim_b.claim_text,
        source_a           = f"{claim_a.submission.party} {claim_a.submission.get_submission_type_display()}"[:200],
        source_b           = f"{claim_b.submission.party} {claim_b.submission.get_submission_type_display()}"[:200],
        passage_ref_a      = verdict["passage_a"],
        passage_ref_b      = verdict["passage_b"],
        relationship_label = verdict["label"],
        ai_relationship_label = verdict["label"],
        explanation        = f"AI-GENERATED: {verdict['explanation']}",
        is_ai_generated    = True,
    )


def _detect_contradictions(submission, claims_saved: list) -> int:
    """
    Compare new claims against all claims from earlier submissions.
    Both prosecution→defence and defence→prosecution comparisons are run.
    Returns count of new contradiction flags created.
    """
    from .models import Claim, ContradictionFlag, ContradictionSeverity
    from ai.llm.base_adapter import get_adapter
    from ai.prompts.templates import contradiction_detection_prompt

    if not claims_saved:
        return 0

    new_claims = [pair[0] for pair in claims_saved]

    # Get all FACTUAL claims from OTHER submissions of the OPPOSING party
    # (symmetrical: we compare whichever party is new against all prior claims
    # from both parties, but filter to FACTUAL claims to keep cost low)
    earlier_claims = Claim.objects.filter(
        submission__case=submission.case,
        claim_type="FACTUAL",
    ).exclude(
        submission=submission,
    ).select_related("submission")[:50]  # cap to avoid token overflow

    if not earlier_claims:
        return 0

    adapter   = get_adapter()
    created   = 0
    max_pairs = 30  # cap total LLM calls per submission

    pairs_checked = 0
    for new_claim in new_claims:
        if new_claim.claim_type != "FACTUAL":
            continue
        for old_claim in earlier_claims:
            if pairs_checked >= max_pairs:
                break

            # Skip pairs already flagged, or already judged and recorded
            already = ContradictionFlag.objects.filter(
                claim_a=new_claim, claim_b=old_claim
            ).exists() or ContradictionFlag.objects.filter(
                claim_a=old_claim, claim_b=new_claim
            ).exists() or _example_exists(submission.case, new_claim, old_claim)
            if already:
                continue

            verdict = judge_claim_pair(new_claim, old_claim, submission.case, adapter)
            pairs_checked += 1
            record_contradiction_example(submission.case, new_claim, old_claim, verdict)
            if not verdict["is_contradiction"]:
                continue

            ContradictionFlag.objects.create(
                case          = submission.case,
                claim_a       = new_claim,
                claim_b       = old_claim,
                passage_a     = verdict["passage_a"] or new_claim.claim_text[:300],
                passage_b     = verdict["passage_b"] or old_claim.claim_text[:300],
                ai_explanation= verdict["explanation"],
                ai_model      = adapter.model_id,
                severity      = verdict["severity"],
            )
            created += 1

    logger.info(
        "Contradiction detection: %d pairs checked, %d flags created for submission %s",
        pairs_checked, created, submission.id,
    )
    return created


def _mark_done(submission) -> None:
    from .models import Submission
    from ai.llm.base_adapter import get_adapter

    adapter = get_adapter()
    Submission.objects.filter(id=submission.id).update(
        extraction_done    = True,
        extraction_model   = adapter.model_id,
        extraction_done_at = timezone.now(),
    )
    # Refresh in-memory instance
    submission.extraction_done = True


# ── Citation re-verification utility ──────────────────────────────────

def reverify_all_citations(submission) -> Dict[str, int]:
    """
    Re-verify all existing LegalCitation records for a submission against
    the current state of the legal knowledge base.  Useful after KB updates.

    Returns counts of each verification status.
    """
    from .models import LegalCitation, CitationVerificationStatus
    from apps.legal_sources.models import Section

    counts = {s[0]: 0 for s in CitationVerificationStatus.choices}

    for cit in LegalCitation.objects.filter(submission=submission):
        if not cit.act_code or not cit.section_number:
            cit.verification_status = CitationVerificationStatus.UNVERIFIED
            cit.save(update_fields=["verification_status"])
            counts[CitationVerificationStatus.UNVERIFIED] += 1
            continue

        section = Section.objects.filter(
            act__code=cit.act_code, section_number=cit.section_number
        ).first()

        if section is None:
            vstatus = CitationVerificationStatus.NOT_FOUND
            cit.verified_section = None
        elif cit.verbatim_text and len(cit.verbatim_text) > 20:
            if cit.verbatim_text[:100] in section.statutory_text:
                vstatus = CitationVerificationStatus.VERIFIED_MATCH
            else:
                vstatus = CitationVerificationStatus.MISMATCH
        else:
            vstatus = CitationVerificationStatus.VERIFIED_EXISTS
            cit.verified_section = section

        cit.verification_status = vstatus
        cit.save(update_fields=["verification_status", "verified_section"])
        counts[vstatus] += 1

    return counts
