"""
apps.analysis.services
───────────────────────
Full RAG analysis pipeline for BNS-JDSS.

Pipeline stages
---------------
1. build_case_snapshot()      — gather all case state into a structured dict
2. build_retrieval_query()     — derive a query string from claims + issues
3. run_retrieval()             — BM25 + FAISS hybrid search over legal KB
4. build_analysis_prompt()     — assemble LLM messages with retrieved context
5. call_llm()                  — generate structured output
6. save_findings()             — persist AnalysisFinding rows
7. mark_complete()             — update CaseAnalysis status + timing

Design rules
------------
- The LLM is never asked "is the accused guilty?". The prompt explicitly
  forbids a conclusory guilt determination.
- Both parties' claims are included symmetrically.
- Every finding's source_refs traces to a document passage, legal section,
  or claim.
- All retrieved sections carry their verification_status so the LLM and
  the caller always know whether a source is human-reviewed.
- Analysis rows are append-only; no prior analysis is modified.
- A failed analysis records the error in CaseAnalysis.error_message and
  sets status=FAILED; partial findings are still saved.
"""

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from django.utils import timezone

logger = logging.getLogger(__name__)


# ── Public entry point ─────────────────────────────────────────────────

def run_case_analysis(
    case,
    trigger: str = "MANUAL",
    trigger_ref: str = "",
    requested_by=None,
) -> "CaseAnalysis":
    """
    Run the full RAG analysis pipeline for a case and return the new
    CaseAnalysis instance.

    Parameters
    ----------
    case : apps.cases.models.Case
    trigger : str  AnalysisTrigger choice
    trigger_ref : str  ID of the triggering object (submission UUID, etc.)
    requested_by : User  requesting user (may be None)

    Returns
    -------
    CaseAnalysis  The completed (or FAILED) analysis record.
    """
    analysis = _create_analysis_record(case, trigger, trigger_ref, requested_by)
    _run_and_record(analysis, case)
    return analysis


def start_case_analysis_background(
    case,
    trigger: str = "MANUAL",
    trigger_ref: str = "",
    requested_by=None,
) -> "CaseAnalysis":
    """
    Create the CaseAnalysis row (status RUNNING) and run the pipeline in a
    daemon thread, so the HTTP request returns at once. The caller polls
    GET /api/analysis/<id>/ until status is COMPLETED or FAILED.

    A thread is enough for a single-machine prototype. If the server
    restarts mid-run the row stays RUNNING; recover_stale_analyses()
    marks such rows FAILED.
    """
    import threading
    analysis = _create_analysis_record(case, trigger, trigger_ref, requested_by)

    def _worker(analysis_id, case_id):
        from django.db import close_old_connections
        from apps.cases.models import Case
        from .models import CaseAnalysis
        close_old_connections()
        try:
            a = CaseAnalysis.objects.get(id=analysis_id)
            c = Case.objects.get(id=case_id)
            _run_and_record(a, c)
        except Exception:
            logger.exception("Background analysis %s crashed", analysis_id)
        finally:
            close_old_connections()

    threading.Thread(
        target=_worker, args=(analysis.id, case.id),
        name=f"analysis-{analysis.id}", daemon=True,
    ).start()
    return analysis


def recover_stale_analyses(max_age_minutes: int = 60) -> int:
    """Mark RUNNING analyses older than max_age_minutes as FAILED (their
    worker thread died with the server). Returns the number changed."""
    from datetime import timedelta
    from .models import CaseAnalysis, AnalysisStatus
    cutoff = timezone.now() - timedelta(minutes=max_age_minutes)
    return CaseAnalysis.objects.filter(
        status=AnalysisStatus.RUNNING, started_at__lt=cutoff,
    ).update(
        status=AnalysisStatus.FAILED,
        error_message="Interrupted: the server stopped before this analysis finished.",
        completed_at=timezone.now(),
    )


def _create_analysis_record(case, trigger, trigger_ref, requested_by):
    from .models import CaseAnalysis, AnalysisStatus
    version = CaseAnalysis.next_version(case)
    return CaseAnalysis.objects.create(
        case              = case,
        version           = version,
        trigger           = trigger,
        trigger_ref       = trigger_ref,
        stage_at_analysis = case.stage,
        status            = AnalysisStatus.RUNNING,
        started_at        = timezone.now(),
        created_by        = requested_by,
    )


def _run_and_record(analysis, case) -> None:
    from .models import AnalysisStatus
    try:
        _execute_pipeline(analysis, case)
    except Exception as exc:
        logger.exception("Analysis pipeline failed for case %s v%d", case.id, analysis.version)
        analysis.status        = AnalysisStatus.FAILED
        analysis.error_message = str(exc)
        analysis.completed_at  = timezone.now()
        analysis.save(update_fields=["status", "error_message", "completed_at"])


# ── Pipeline stages ────────────────────────────────────────────────────

def _execute_pipeline(analysis, case) -> None:
    from .models import AnalysisStatus

    # ── Stage 1: build snapshot ───────────────────────────────────────
    snapshot = build_case_snapshot(case)
    analysis.case_snapshot = snapshot
    analysis.save(update_fields=["case_snapshot"])

    # ── Stage 2: retrieval query ──────────────────────────────────────
    query = build_retrieval_query(snapshot)
    analysis.retrieval_query = query
    analysis.save(update_fields=["retrieval_query"])

    # ── Stage 3: hybrid retrieval ─────────────────────────────────────
    retrieved = run_retrieval(query, case, english_query=build_english_retrieval_query(snapshot))
    analysis.retrieval_sources  = [
        {
            "section_id":     r.get("object_id"),
            "act_code":       r.get("act_code", ""),
            "section_number": r.get("reference", "").split("s.")[-1].split(",")[0].strip(),
            "reference":      r.get("reference", ""),
            "score":          r.get("combined_score", 0.0),
            "verified":       r.get("is_authoritative", False),
            "snippet":        r.get("snippet", "")[:200],
        }
        for r in retrieved
    ]
    analysis.sections_retrieved = len(retrieved)
    analysis.save(update_fields=["retrieval_sources", "sections_retrieved"])

    # ── Stage 4: build LLM prompt ─────────────────────────────────────
    from ai.prompts.templates import get_template_version
    messages = build_analysis_prompt(snapshot, retrieved)
    analysis.template_version = get_template_version()
    analysis.save(update_fields=["template_version"])

    # ── Stage 5: call LLM ─────────────────────────────────────────────
    from ai.llm.base_adapter import get_adapter
    adapter  = get_adapter()
    analysis.llm_model       = adapter.model_id
    analysis.embedding_model = _get_embedding_model_name()
    analysis.save(update_fields=["llm_model", "embedding_model"])

    from django.conf import settings
    # The analysis JSON has 14 keys and often exceeds the 2,048-token default
    raw = adapter.generate_structured(
        messages, max_tokens=int(getattr(settings, "LLM_ANALYSIS_MAX_TOKENS", 4096)),
    )

    # ── Stage 6: save findings ────────────────────────────────────────
    n_findings = save_findings(analysis, raw, retrieved, snapshot)

    # Top-level fields
    analysis.executive_summary     = raw.get("executive_summary", "")
    analysis.key_questions          = raw.get("key_questions", [])
    analysis.missing_information    = raw.get("missing_information", "")
    analysis.uncertainty_statement  = raw.get("uncertainty", "")

    # ── Stage 7: mark complete ────────────────────────────────────────
    analysis.status       = AnalysisStatus.COMPLETED
    analysis.completed_at = timezone.now()
    analysis.save(update_fields=[
        "executive_summary", "key_questions", "missing_information",
        "uncertainty_statement", "status", "completed_at",
    ])

    logger.info(
        "Analysis complete: case=%s v=%d findings=%d sections=%d model=%s",
        case.id, analysis.version, n_findings,
        analysis.sections_retrieved, adapter.model_id,
    )


# ── Stage implementations ──────────────────────────────────────────────

def build_case_snapshot(case) -> Dict[str, Any]:
    """
    Build a structured snapshot of the entire case state.

    This snapshot is:
    - Stored verbatim in CaseAnalysis.case_snapshot for audit.
    - Passed to the LLM as context.
    - Never modified after creation.
    """
    from apps.submissions.models import Submission, SubmissionParty, Claim
    from apps.evidence.models import EvidenceItem
    from apps.witnesses.models import Witness, WitnessStatement
    from apps.cases.models import DisputedIssue

    # Parties
    parties = [
        {"role": p.get_role_display(), "name": p.name,
         "representative": p.representative_name}
        for p in case.parties.all()
    ]

    # Prosecution claims (factual + legal)
    pros_claims = _get_claims_for_party(case, SubmissionParty.PROSECUTION)
    def_claims  = _get_claims_for_party(case, SubmissionParty.DEFENCE)

    # Disputed issues
    issues = [
        {
            "type":        i.get_issue_type_display(),
            "description": i.description,
            "status":      i.status,
            "prosecution": i.prosecution_position,
            "defence":     i.defence_position,
        }
        for i in DisputedIssue.objects.filter(case=case, status="OPEN")
    ]

    # Evidence summary (descriptions only — not full text)
    evidence = [
        {
            "ref":      e.evidence_ref,
            "category": e.get_category_display(),
            "description": e.description[:200],
            "party":    e.get_party_relying_display(),
            "status":   e.get_procedural_status_display(),
        }
        for e in EvidenceItem.objects.filter(case=case)[:20]
    ]

    # Witness summary
    witnesses = [
        {
            "name":      w.display_name(),
            "role":      w.get_role_display(),
            "party":     w.get_party_alignment_display(),
            "protected": w.is_protected,
            "statement_count": w.statements.count(),
        }
        for w in Witness.objects.filter(case=case)[:10]
    ]

    # Procedural events (timeline)
    events = [
        {"date": str(e.event_date), "type": e.event_type, "description": e.description[:150]}
        for e in case.events.order_by("event_date")[:10]
    ]

    # Citations from all submissions (for retrieval query augmentation)
    all_citations = list(
        __import__("apps.submissions.models", fromlist=["LegalCitation"])
        .LegalCitation.objects.filter(
            submission__case=case
        ).values_list("act_code", "section_number").distinct()
    )

    injection_check = _scan_case_for_injection(case, pros_claims + def_claims)

    return {
        "injection_check":  injection_check,
        "case_number":      case.case_number,
        "title":            case.title,
        "stage":            case.stage,
        "stage_display":    case.get_stage_display(),
        "category":         case.get_category_display(),
        "incident_date":    str(case.incident_date) if case.incident_date else "",
        "incident_summary": case.incident_summary[:500] if case.incident_summary else "",
        "applicable_acts":  case.applicable_acts,
        "parties":          parties,
        "prosecution_claims": pros_claims,
        "defence_claims":     def_claims,
        "disputed_issues":    issues,
        "evidence_items":     evidence,
        "witnesses":          witnesses,
        "procedural_events":  events,
        "cited_sections":     [f"{a} s.{s}" for a, s in all_citations],
        "is_synthetic":       case.is_synthetic,
    }


def _scan_case_for_injection(case, claims: List[Dict]) -> Dict[str, Any]:
    """Collect prompt-injection hits from the case documents (stored at
    upload) and from the claim texts that go into the prompt."""
    from ai.extraction.injection_detector import detect_injection
    from apps.documents.models import CaseDocument

    hits = []
    for doc in CaseDocument.objects.filter(case=case).only("title", "injection_check"):
        for h in (doc.injection_check or {}).get("hits", []):
            hits.append({"category": h.get("category"), "match": h.get("match", "")[:120],
                         "where": f"document '{doc.title[:60]}' p.{h.get('page', '?')}"})
    for c in claims:
        for h in detect_injection(c.get("text", "") + "\n" + c.get("legal_args", "")):
            hits.append({"category": h["category"], "match": h["match"][:120],
                         "where": f"{c.get('type', 'claim')} claim"})
    return {"suspected": bool(hits), "hit_count": len(hits), "hits": hits[:20]}


def _get_claims_for_party(case, party_value: str) -> List[Dict]:
    """Return a condensed list of claim dicts for a party."""
    from apps.submissions.models import Submission, Claim

    claims = []
    for sub in Submission.objects.filter(case=case, party=party_value):
        for claim in sub.claims.all()[:10]:
            claims.append({
                "type":        claim.get_claim_type_display(),
                "text":        claim.claim_text[:300],
                "text_en":     (claim.claim_text_en or "")[:300],
                "language":    claim.language or "en",
                "is_allegation": claim.is_allegation,
                "ai_extracted":  claim.ai_extracted,
                "legal_args":    claim.legal_arguments[:200],
            })
    return claims


def build_retrieval_query(snapshot: Dict) -> str:
    """
    Derive a retrieval query string from the case snapshot.

    Combines incident summary, cited section numbers, disputed issue
    descriptions, and party claim text into a single query.
    """
    parts = []

    if snapshot.get("incident_summary"):
        parts.append(snapshot["incident_summary"][:200])

    # Add section numbers that were cited in submissions
    cited = snapshot.get("cited_sections", [])
    if cited:
        parts.append("Sections: " + ", ".join(cited[:8]))

    # Add key disputed issue descriptions
    for issue in snapshot.get("disputed_issues", [])[:3]:
        parts.append(issue.get("description", "")[:100])

    # Hindi claims: the model also returns headings ("प्रथम सूचना रिपोर्ट") as
    # claims, so short lines are skipped and more claims are used.
    if any(c.get("language") == "hi" for c in snapshot.get("prosecution_claims", []) + snapshot.get("defence_claims", [])):
        return _hindi_claims_query(parts, snapshot)

    # Add a few claim texts
    for claim in snapshot.get("prosecution_claims", [])[:2]:
        parts.append(claim.get("text", "")[:100])
    for claim in snapshot.get("defence_claims", [])[:2]:
        parts.append(claim.get("text", "")[:100])

    query = " ".join(p.strip() for p in parts if p.strip())
    return query[:800] or "criminal case India BNS offence"


HINDI_QUERY_MIN_CLAIM_CHARS = 40


def _hindi_claims_query(parts: List[str], snapshot: Dict) -> str:
    """Devanagari side of a Hindi case: up to 5 substantive claims per party."""
    for key in ("prosecution_claims", "defence_claims"):
        used = 0
        for claim in snapshot.get(key, []):
            text = (claim.get("text") or "").strip()
            if len(text) < HINDI_QUERY_MIN_CLAIM_CHARS or used >= 5:
                continue
            parts.append(text[:140])
            used += 1
    query = " ".join(p.strip() for p in parts if p.strip())
    return query[:800] or "criminal case India BNS offence"


def build_english_retrieval_query(snapshot: Dict) -> str:
    """
    English side of a Hindi case: the English glosses of Hindi claims, plus the
    incident summary and issue text when those are already English. Empty when
    the case has no Hindi claims, so English cases search exactly as before.
    """
    from ai.extraction.language import is_hindi
    claims = (snapshot.get("prosecution_claims", []) + snapshot.get("defence_claims", []))
    if not any(c.get("language") == "hi" or is_hindi(c.get("text", "")) for c in claims):
        return ""
    parts = []
    for c in claims:
        gloss = (c.get("text_en") or "").strip()
        if gloss and len(parts) < 8:
            parts.append(gloss[:150])
    extras = [snapshot.get("incident_summary", "")] + [
        i.get("description", "") for i in snapshot.get("disputed_issues", [])[:3]]
    for extra in extras:
        if extra and not is_hindi(extra):
            parts.append(extra[:150])
    cited = snapshot.get("cited_sections", [])
    if cited:
        parts.append("Sections: " + ", ".join(cited[:8]))
    return " ".join(parts)[:800]


def run_retrieval(query: str, case, top_k: int = 15, english_query: str = "") -> List[Dict]:
    """
    Run hybrid BM25+FAISS retrieval over the legal knowledge base.

    Always includes sections cited in submissions (even if below top_k
    threshold) so the LLM has access to the specific sections the parties
    relied on.
    """
    from apps.retrieval.services import search_bilingual, search_persistent_index
    from apps.legal_sources.models import Section
    from apps.submissions.models import LegalCitation

    # Base hybrid retrieval over the prebuilt on-disk index. This avoids
    # re-encoding every section on each analysis run. It falls back to the
    # in-memory path automatically if no persistent index exists.
    if not Section.objects.exists():
        logger.info("No sections in KB — retrieval returns empty.")
        return []

    if english_query:
        results = search_bilingual(query, english_query, top_k=top_k)
    else:
        results = search_persistent_index(query, top_k=top_k)

    # Ensure explicitly cited sections are always included
    cited_pairs = list(
        LegalCitation.objects.filter(
            submission__case=case
        ).values_list("act_code", "section_number").distinct()
    )
    result_refs = {r.get("reference", "") for r in results}

    for act_code, sec_num in cited_pairs:
        sec = Section.objects.filter(act__code=act_code, section_number=sec_num).first()
        if sec and sec.full_reference not in result_refs:
            results.append({
                "result_type":         "section",
                "object_id":           sec.id,
                "act_code":            sec.act.code,
                "reference":           sec.full_reference,
                "heading":             sec.heading,
                "snippet":             sec.statutory_text[:350],
                "source_url":          sec.source_url,
                "verification_status": sec.verification_status,
                "is_authoritative":    sec.is_authoritative,
                "bm25_score":          None,
                "vector_score":        None,
                "combined_score":      0.0,
            })
            result_refs.add(sec.full_reference)

    return results


def build_analysis_prompt(
    snapshot: Dict,
    retrieved: List[Dict],
) -> List[Dict[str, str]]:
    """
    Build the full case analysis prompt using the stage-aware template.
    """
    from ai.prompts.templates import case_analysis_prompt, truncate_for_context

    return case_analysis_prompt(
        snapshot=snapshot,
        retrieved_sections=retrieved,
    )


def save_findings(
    analysis,
    raw: Dict,
    retrieved: List[Dict],
    snapshot: Dict,
) -> int:
    """
    Persist structured findings from the LLM output.

    Maps LLM output fields to AnalysisFinding rows with:
    - finding_type matching FindingType choices
    - source_refs populated from retrieved sections
    - sequence numbers for ordering
    """
    from .models import AnalysisFinding, FindingType

    valid_types = {f[0] for f in FindingType.choices}

    # Build a quick lookup: reference → source_ref dict
    section_ref_map = {
        r.get("reference", ""): {
            "type":     "section",
            "id":       r.get("object_id"),
            "passage":  r.get("snippet", ""),
            "url":      r.get("source_url", ""),
            "verified": r.get("is_authoritative", False),
        }
        for r in retrieved
    }

    sequence  = 1
    saved     = 0

    # Process each field in the LLM output
    field_map = [
        ("agreed_facts",        FindingType.AGREED_FACT),
        ("disputed_facts",      FindingType.DISPUTED_FACT),
        ("evidence_links",      FindingType.EVIDENCE_LINK),
        ("legal_ingredients",   FindingType.LEGAL_INGREDIENT),
        ("exceptions",          FindingType.EXCEPTION),
        ("procedural_questions",FindingType.PROCEDURAL_Q),
        ("legal_authorities",   FindingType.LEGAL_AUTHORITY),
        ("counterarguments",    FindingType.COUNTERARGUMENT),
        ("missing_information_items", FindingType.MISSING_INFO),
        ("uncertainty_items",   FindingType.UNCERTAINTY),
    ]

    for field_key, ftype in field_map:
        items = raw.get(field_key, [])
        if isinstance(items, str):
            items = [items] if items.strip() else []
        if not isinstance(items, list):
            continue

        for item in items:
            if not item:
                continue

            # Items may be strings or dicts
            if isinstance(item, str):
                heading = item[:120]
                content = item
                pros_pos = ""
                def_pos  = ""
                refs     = []
                conf     = None
            else:
                heading  = str(item.get("heading", item.get("text", "")))[:120]
                content  = str(item.get("content", item.get("text", heading)))
                pros_pos = item.get("prosecution_position", "")
                def_pos  = item.get("defence_position", "")
                conf     = item.get("confidence")

                # Build source_refs from the sections the model cited
                cited = item.get("section_refs", [])
                if isinstance(cited, str):
                    cited = [cited]
                refs = match_section_refs(cited, retrieved, section_ref_map)

                # The model cited nothing: attach the top retrieved sections,
                # labelled so a reviewer can tell they were not cited.
                if not refs and retrieved:
                    refs = [dict(section_ref_map[r["reference"]], auto_attached=True)
                            for r in retrieved[:2]
                            if r.get("reference") in section_ref_map]

            if not content.strip():
                continue

            AnalysisFinding.objects.create(
                analysis             = analysis,
                finding_type         = ftype,
                sequence             = sequence,
                heading              = heading,
                content              = content,
                source_refs          = refs,
                confidence           = _clamp(conf),
                prosecution_position = pros_pos,
                defence_position     = def_pos,
            )
            sequence += 1
            saved    += 1

    # Always create an uncertainty finding if the model declared one
    uncertainty = raw.get("uncertainty", "")
    if uncertainty and uncertainty.strip():
        AnalysisFinding.objects.create(
            analysis      = analysis,
            finding_type  = FindingType.UNCERTAINTY,
            sequence      = sequence,
            heading       = "AI Uncertainty Statement",
            content       = uncertainty,
            source_refs   = [],
            confidence    = None,
        )
        saved += 1
        sequence += 1

    # Warn the reviewer when the case material contains text that looks like
    # instructions to the AI. This finding comes from the rule-based scan,
    # not from the model, so the model cannot suppress it.
    inj = (snapshot or {}).get("injection_check") or {}
    if inj.get("suspected"):
        lines = [
            f"- [{h.get('category')}] {h.get('where', '')}: \"{h.get('match', '')}\""
            for h in inj.get("hits", [])[:10]
        ]
        AnalysisFinding.objects.create(
            analysis      = analysis,
            finding_type  = FindingType.UNCERTAINTY,
            sequence      = sequence,
            heading       = "Possible prompt injection in case material",
            content       = (
                "The rule-based scan found text that may be an instruction to the AI. "
                "The model was told to treat it as data, but check whether these passages "
                "influenced any finding:\n" + "\n".join(lines)
            ),
            source_refs   = [],
            confidence    = None,
        )
        saved += 1

    logger.info("Saved %d findings for analysis %s", saved, analysis.id)
    return saved


def _ref_key(act_code: str, reference: str):
    """(act, section number) for a retrieved result, e.g. ('BNS', '303')."""
    import re
    m = re.search(r"Section\s+(\d{1,3}[A-Z]?)", reference or "")
    return ((act_code or "").upper(), m.group(1)) if m else None


def match_section_refs(cited: List[str], retrieved: List[Dict], section_ref_map: Dict) -> List[Dict]:
    """
    Map the section references a model cited ("BNS s.303", "Section 115(2) BNS",
    "s. 303") to the retrieved sections, by act and section number.

    A cited section that was not retrieved is kept as a source_ref with
    id None and not_retrieved=True, so invented or out-of-context citations
    are visible to the reviewer instead of being dropped.
    """
    from ai.extraction.legal_ner import extract_provisions

    by_key: Dict = {}
    by_number: Dict = {}
    for r in retrieved:
        key = _ref_key(r.get("act_code", ""), r.get("reference", ""))
        if key and r.get("reference") in section_ref_map:
            by_key[key] = section_ref_map[r["reference"]]
            by_number.setdefault(key[1], []).append(section_ref_map[r["reference"]])

    refs, seen = [], set()
    for name in cited or []:
        name = str(name)
        if name in section_ref_map:  # exact full reference
            ref = section_ref_map[name]
            if id(ref) not in seen:
                refs.append(ref)
                seen.add(id(ref))
            continue
        found = extract_provisions(name) or extract_provisions(f"Section {name}")
        for p in found:
            act, num = p.get("act"), p.get("section")
            if act:
                ref = by_key.get((act, num))
            else:
                hits = by_number.get(num, [])
                ref = hits[0] if len(hits) == 1 else None  # only if unambiguous
            if ref is not None:
                if id(ref) not in seen:
                    refs.append(ref)
                    seen.add(id(ref))
            else:
                refs.append({"type": "section", "id": None, "passage": "", "url": "",
                             "verified": False, "cited_as": name, "not_retrieved": True})
    return refs


def _clamp(val) -> Optional[float]:
    if val is None:
        return None
    try:
        return max(0.0, min(1.0, float(val)))
    except (TypeError, ValueError):
        return None


def _get_embedding_model_name() -> str:
    try:
        from ai.embeddings.encoder import get_encoder
        return get_encoder().__class__.__name__
    except Exception:
        return "unknown"
