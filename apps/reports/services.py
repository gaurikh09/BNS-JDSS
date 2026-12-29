"""
apps.reports.services
──────────────────────
Decision-support report generator for BNS-JDSS.

Generates all 18 required report sections from the case state and the
associated CaseAnalysis findings.

Section map
-----------
 1  Case Metadata and Procedural Stage
 2  Documents Reviewed
 3  Case Chronology
 4  Relevant Statutory Provisions
 5  Issues Requiring Determination
 6  Prosecution Arguments
 7  Defence Arguments
 8  Evidence Analysis
 9  Contradictions and Limitations
10  Witness-Related Issues
11  Relevant Precedents and Legal Authorities
12  Procedural Questions
13  Missing Information and Unresolved Matters
14  Alternative Interpretations
15  Suggested Questions for Human Review
16  Source and Version References
17  AI Limitations and Uncertainty
18  Human Reviewer Comments and Changes

Design rules
------------
- Every section's original_content is AI-generated and labelled as such.
- Section 18 is intentionally left blank by the generator — it is for
  the human reviewer only.
- Judicial decisions are never included in the AI-generated sections.
- All source_refs trace to legal sections, documents, or findings.
- The report is usable even when the analysis has no findings (graceful).
"""

import logging
from typing import Any, Dict, List, Optional

from django.utils import timezone

logger = logging.getLogger(__name__)


# ── Public entry point ─────────────────────────────────────────────────

def generate_report(case, analysis, requested_by=None):
    """
    Generate a new versioned DecisionSupportReport from a CaseAnalysis.

    Parameters
    ----------
    case : apps.cases.models.Case
    analysis : apps.analysis.models.CaseAnalysis
    requested_by : User | None

    Returns
    -------
    DecisionSupportReport
    """
    from .models import DecisionSupportReport, ReportSection, SECTION_NUMBERS, ReportStatus

    version = DecisionSupportReport.next_version(case)

    # Mark any previous DRAFT reports as superseded
    prev = (
        DecisionSupportReport.objects
        .filter(case=case, status=ReportStatus.DRAFT)
        .order_by("-version")
        .first()
    )

    report = DecisionSupportReport.objects.create(
        case            = case,
        analysis        = analysis,
        version         = version,
        stage_at_report = case.stage,
        status          = ReportStatus.DRAFT,
        report_title    = f"Decision-Support Report — {case.title} (v{version})",
        generated_by    = requested_by,
        supersedes      = prev,
    )

    if prev:
        from .models import ReportStatus as RS
        prev.status = RS.SUPERSEDED
        prev.save(update_fields=["status"])

    # Build all 18 sections
    builders = _get_section_builders()
    context  = _build_context(case, analysis)

    for section_num, section_title in SECTION_NUMBERS:
        builder_fn = builders.get(section_num, _section_placeholder)
        try:
            content, source_refs = builder_fn(context, section_num)
        except Exception as exc:
            logger.warning("Section %d builder failed: %s", section_num, exc)
            content     = f"[Section generation failed: {exc}]"
            source_refs = []

        ReportSection.objects.create(
            report          = report,
            section_number  = section_num,
            section_title   = section_title,
            original_content= content,
            source_refs     = source_refs,
        )

    logger.info(
        "Report v%d generated for case %s (%d sections)",
        version, case.case_number, report.sections.count(),
    )
    return report


# ── Context builder ────────────────────────────────────────────────────

def _build_context(case, analysis) -> Dict[str, Any]:
    """Gather all data needed by section builders into one dict."""
    from apps.submissions.models import Submission, SubmissionParty, Claim
    from apps.evidence.models import EvidenceItem
    from apps.witnesses.models import Witness
    from apps.cases.models import DisputedIssue
    from apps.documents.models import CaseDocument
    from apps.legal_sources.models import Section as LegalSection
    from apps.analysis.models import FindingType

    findings = list(analysis.findings.all().order_by("sequence")) if analysis else []

    def findings_of_type(*ftypes):
        return [f for f in findings if f.finding_type in ftypes]

    # Collect retrieval sources from analysis
    retrieved_sections = []
    if analysis and analysis.retrieval_sources:
        ids = [r.get("section_id") for r in analysis.retrieval_sources if r.get("section_id")]
        retrieved_sections = list(
            LegalSection.objects.filter(id__in=ids).select_related("act")
        )

    return {
        "case":               case,
        "analysis":           analysis,
        "findings":           findings,
        "agreed_facts":       findings_of_type(FindingType.AGREED_FACT),
        "disputed_facts":     findings_of_type(FindingType.DISPUTED_FACT),
        "evidence_findings":  findings_of_type(FindingType.EVIDENCE_LINK),
        "legal_ingredients":  findings_of_type(FindingType.LEGAL_INGREDIENT),
        "exceptions":         findings_of_type(FindingType.EXCEPTION),
        "procedural_qs":      findings_of_type(FindingType.PROCEDURAL_Q),
        "authorities":        findings_of_type(FindingType.LEGAL_AUTHORITY),
        "counterarguments":   findings_of_type(FindingType.COUNTERARGUMENT),
        "missing_info":       findings_of_type(FindingType.MISSING_INFO),
        "uncertainty":        findings_of_type(FindingType.UNCERTAINTY),
        "documents":          list(CaseDocument.objects.filter(case=case).order_by("uploaded_at")),
        "evidence_items":     list(EvidenceItem.objects.filter(case=case)),
        "witnesses":          list(Witness.objects.filter(case=case)),
        "disputed_issues":    list(DisputedIssue.objects.filter(case=case, status="OPEN")),
        "pros_submissions":   list(Submission.objects.filter(case=case, party=SubmissionParty.PROSECUTION)),
        "def_submissions":    list(Submission.objects.filter(case=case, party=SubmissionParty.DEFENCE)),
        "retrieved_sections": retrieved_sections,
        "snapshot":           analysis.case_snapshot if analysis else {},
    }


# ── Section builders ──────────────────────────────────────────────────

def _get_section_builders() -> Dict[int, Any]:
    return {
        1:  _s01_case_metadata,
        2:  _s02_documents_reviewed,
        3:  _s03_chronology,
        4:  _s04_statutory_provisions,
        5:  _s05_issues,
        6:  _s06_prosecution_arguments,
        7:  _s07_defence_arguments,
        8:  _s08_evidence_analysis,
        9:  _s09_contradictions,
        10: _s10_witness_issues,
        11: _s11_authorities,
        12: _s12_procedural_questions,
        13: _s13_missing_information,
        14: _s14_alternative_interpretations,
        15: _s15_suggested_questions,
        16: _s16_source_references,
        17: _s17_ai_limitations,
        18: _s18_reviewer_comments,
    }


def _label(text: str) -> str:
    """Prepend the mandatory AI-generated label."""
    return f"[AI-GENERATED DECISION SUPPORT — NOT A COURT FINDING]\n\n{text}"


def _section_placeholder(ctx, num) -> tuple:
    return _label(f"Section {num} content not yet generated."), []


# ── Individual section builders ────────────────────────────────────────

def _s01_case_metadata(ctx, _):
    case     = ctx["case"]
    analysis = ctx["analysis"]
    snap     = ctx["snapshot"]

    parties_text = "\n".join(
        f"  • {p.get('role','?')}: {p.get('name','?')}"
        + (f" (repr.: {p['representative']})" if p.get("representative") else "")
        for p in snap.get("parties", [])
    ) or "  No parties recorded."

    content = _label(
        f"Case Number   : {case.case_number}\n"
        f"Title         : {case.title}\n"
        f"Category      : {case.get_category_display()}\n"
        f"Current Stage : {case.get_stage_display()}\n"
        f"Court         : {case.court_name or 'Not recorded'}\n"
        f"Jurisdiction  : {case.jurisdiction_district or 'Not recorded'}, "
        f"{case.jurisdiction_state or ''}\n"
        f"Incident Date : {case.incident_date or 'Not recorded'}\n"
        f"Applicable Laws: {', '.join(case.applicable_acts) if case.applicable_acts else 'Not recorded'}\n"
        f"Analysis Basis: Analysis v{analysis.version if analysis else 'N/A'} "
        f"(model: {analysis.llm_model if analysis else 'N/A'})\n\n"
        f"Parties:\n{parties_text}\n\n"
        f"Note: This is a synthetic educational case. "
        f"All names, facts, and figures are fictitious."
        if case.is_synthetic else ""
    )
    return content, []


def _s02_documents_reviewed(ctx, _):
    docs = ctx["documents"]
    if not docs:
        return _label("No documents uploaded for this case."), []

    lines = ["The following documents were reviewed in generating this report:\n"]
    refs  = []
    for d in docs:
        lines.append(
            f"  • [{d.get_document_type_display()}] {d.original_filename} "
            f"(uploaded {d.uploaded_at.strftime('%d %b %Y')}, "
            f"{d.page_count} page(s), status: {d.get_extraction_status_display()})"
        )
        refs.append({
            "type":     "document",
            "id":       str(d.id),
            "passage":  d.original_filename,
            "url":      "",
            "verified": d.extraction_status == "COMPLETED",
        })

    lines.append(
        "\nNote: Successful extraction does not imply authenticity or admissibility."
    )
    return _label("\n".join(lines)), refs


def _s03_chronology(ctx, _):
    case   = ctx["case"]
    events = list(case.events.order_by("event_date"))
    snap   = ctx["snapshot"]

    lines = [f"Incident date: {case.incident_date or 'Not recorded'}\n"]
    if snap.get("incident_summary"):
        lines.append(f"Incident summary: {snap['incident_summary'][:300]}\n")

    if events:
        lines.append("Procedural timeline (recorded events):")
        for e in events:
            lines.append(f"  {e.event_date} — {e.event_type}: {e.description[:150]}")
    else:
        lines.append("No procedural events recorded.")

    lines.append(
        "\nNote: This chronology is based on events entered by authorised users. "
        "It is not independently verified by the AI."
    )
    return _label("\n".join(lines)), []


def _s04_statutory_provisions(ctx, _):
    sections    = ctx["retrieved_sections"]
    ingredients = ctx["legal_ingredients"]
    refs = []

    lines = ["Retrieved statutory provisions relevant to this case:\n"]

    if sections:
        for sec in sections:
            verified = "✓ Extracted" if sec.verification_status != "UNVERIFIED" else "⚠ UNVERIFIED"
            lines.append(f"Section {sec.section_number}, {sec.act.full_name} ({sec.act.year})")
            lines.append(f"  Heading: {sec.heading}")
            lines.append(f"  [{verified}] {sec.statutory_text[:400]}")
            if sec.punishment:
                lines.append(f"  Punishment: {sec.punishment}")
            lines.append(f"  Source: {sec.source_url or 'See knowledge base'}\n")
            refs.append({
                "type":     "section",
                "id":       sec.id,
                "passage":  sec.statutory_text[:200],
                "url":      sec.source_url,
                "verified": sec.is_authoritative,
            })
    else:
        lines.append("No sections retrieved from the knowledge base.")
        lines.append(
            "This may indicate the legal KB has not been indexed. "
            "Run: python manage.py build_legal_index"
        )

    if ingredients:
        lines.append("\nLegal ingredients identified by AI analysis:\n")
        for f in ingredients:
            lines.append(f"  • {f.heading}: {f.content[:300]}")

    lines.append(
        "\nWARNING: Verification status shown above reflects extraction status only. "
        "Sections marked EXTRACTED have not been independently verified against "
        "the official published text. Do not treat any section as authoritative "
        "until marked HUMAN_REVIEWED."
    )
    return _label("\n".join(lines)), refs


def _s05_issues(ctx, _):
    disputed = ctx["disputed_issues"]
    df       = ctx["disputed_facts"]
    af       = ctx["agreed_facts"]

    lines = []

    if af:
        lines.append("AGREED FACTS (AI-identified — require confirmation):")
        for f in af:
            lines.append(f"  • {f.heading}: {f.content[:200]}")
        lines.append("")

    if df:
        lines.append("DISPUTED FACTS (AI-identified — require determination):")
        for f in df:
            lines.append(f"  • {f.heading}")
            if f.prosecution_position:
                lines.append(f"    Prosecution: {f.prosecution_position[:150]}")
            if f.defence_position:
                lines.append(f"    Defence:     {f.defence_position[:150]}")
        lines.append("")

    if disputed:
        lines.append("RECORDED DISPUTED ISSUES:")
        for i in disputed:
            lines.append(f"  • [{i.get_issue_type_display()}] {i.description}")
            if i.prosecution_position:
                lines.append(f"    Prosecution: {i.prosecution_position[:120]}")
            if i.defence_position:
                lines.append(f"    Defence:     {i.defence_position[:120]}")

    if not lines:
        lines = ["No disputed issues or agreed facts have been recorded."]

    lines.append(
        "\nNote: These issues are AI-identified and may be incomplete. "
        "The human reviewer must determine which issues require determination."
    )
    return _label("\n".join(lines)), []


def _s06_prosecution_arguments(ctx, _):
    subs  = ctx["pros_submissions"]
    snap  = ctx["snapshot"]
    claims = snap.get("prosecution_claims", [])

    lines = ["PROSECUTION POSITION\n"]
    lines.append(
        "Note: All items below are ALLEGATIONS unless changed by a recorded court finding.\n"
    )

    if subs:
        for sub in subs:
            lines.append(
                f"Submission: {sub.get_submission_type_display()} "
                f"({sub.filed_date or 'date not recorded'})"
            )
            if sub.summary:
                lines.append(f"  Summary: {sub.summary[:400]}")
            lines.append("")

    if claims:
        lines.append("Extracted claims (AI-identified — ALLEGATIONS):")
        for c in claims[:10]:
            lines.append(f"  [ALLEGATION][{c.get('type','?')}] {c.get('text','')[:250]}")
    else:
        lines.append("No prosecution claims extracted.")

    return _label("\n".join(lines)), []


def _s07_defence_arguments(ctx, _):
    subs  = ctx["def_submissions"]
    snap  = ctx["snapshot"]
    claims = snap.get("defence_claims", [])

    lines = ["DEFENCE POSITION\n"]
    lines.append(
        "Note: All items below are ALLEGATIONS unless changed by a recorded court finding.\n"
    )

    if subs:
        for sub in subs:
            lines.append(
                f"Submission: {sub.get_submission_type_display()} "
                f"({sub.filed_date or 'date not recorded'})"
            )
            if sub.summary:
                lines.append(f"  Summary: {sub.summary[:400]}")
            lines.append("")

    if claims:
        lines.append("Extracted claims (AI-identified — ALLEGATIONS):")
        for c in claims[:10]:
            lines.append(f"  [ALLEGATION][{c.get('type','?')}] {c.get('text','')[:250]}")
    else:
        lines.append("No defence claims extracted.")

    lines.append(
        "\nNote: Both prosecution and defence arguments are analysed at the same depth."
    )
    return _label("\n".join(lines)), []


def _s08_evidence_analysis(ctx, _):
    items    = ctx["evidence_items"]
    findings = ctx["evidence_findings"]

    lines = ["EVIDENCE REGISTER SUMMARY\n"]
    lines.append(
        "WARNING: The AI does not determine authenticity, admissibility, "
        "or conclusiveness of any evidence item.\n"
    )

    if items:
        for e in items:
            lines.append(
                f"  {e.evidence_ref} [{e.get_category_display()}] "
                f"({e.get_party_relying_display()}) — {e.description[:200]}"
            )
            lines.append(
                f"    Procedural status: {e.get_procedural_status_display()}"
            )
    else:
        lines.append("No evidence items registered.")

    if findings:
        lines.append("\nAI-IDENTIFIED EVIDENCE LINKS:")
        for f in findings:
            lines.append(f"  • {f.heading}: {f.content[:250]}")

    return _label("\n".join(lines)), []


def _s09_contradictions(ctx, _):
    from apps.submissions.models import ContradictionFlag
    case  = ctx["case"]
    flags = list(ContradictionFlag.objects.filter(case=case).order_by("-detected_at")[:20])

    lines = ["AI-FLAGGED CONTRADICTIONS\n"]
    lines.append(
        "Note: These are AI-identified apparent contradictions. "
        "They are NOT findings of fact. The human reviewer must assess materiality.\n"
    )

    if flags:
        for i, flag in enumerate(flags, 1):
            party_a = flag.claim_a.submission.get_party_display()
            party_b = flag.claim_b.submission.get_party_display()
            lines.append(
                f"{i}. [{flag.get_severity_display()}] {party_a} vs {party_b} "
                f"(status: {flag.get_status_display()})"
            )
            lines.append(f"   Claim A: {flag.passage_a[:150]}")
            lines.append(f"   Claim B: {flag.passage_b[:150]}")
            lines.append(f"   AI Explanation: {flag.ai_explanation[:250]}")
            if flag.resolution_note:
                lines.append(f"   Reviewer resolution: {flag.resolution_note[:150]}")
            lines.append("")
    else:
        lines.append("No contradiction flags recorded.")

    return _label("\n".join(lines)), []


def _s10_witness_issues(ctx, _):
    witnesses = ctx["witnesses"]

    lines = ["WITNESS SUMMARY\n"]
    lines.append(
        "Note: The AI does not assess credibility, truthfulness, or reliability "
        "of any witness. Those determinations belong exclusively to the court.\n"
    )

    if witnesses:
        for w in witnesses:
            name = w.display_name()
            lines.append(
                f"  {name} [{w.get_role_display()}] "
                f"({w.get_party_alignment_display()}) — "
                f"{w.statements.count()} statement(s)"
            )
            if w.is_protected:
                lines.append("    [IDENTITY PROTECTED]")

            # Summarise inconsistencies
            inc_count = w.inconsistencies.filter(resolution="UNRESOLVED").count()
            if inc_count:
                lines.append(
                    f"    ⚠ {inc_count} unresolved inconsistency flag(s). "
                    "Human review required."
                )
    else:
        lines.append("No witnesses registered.")

    return _label("\n".join(lines)), []


def _s11_authorities(ctx, _):
    findings  = ctx["authorities"]
    sections  = ctx["retrieved_sections"]
    refs = []

    lines = ["RETRIEVED LEGAL AUTHORITIES\n"]

    if findings:
        for f in findings:
            lines.append(f"  • {f.heading}")
            lines.append(f"    {f.content[:300]}")
            lines.append("")
            for r in f.source_refs[:2]:
                refs.append(r)

    if sections:
        lines.append("Retrieved statutory provisions (verification status shown):")
        for sec in sections:
            vs = sec.get_verification_status_display()
            lines.append(
                f"  • Section {sec.section_number} {sec.act.code}: "
                f"{sec.heading} [{vs}]"
            )
            if sec.source_url:
                lines.append(f"    Source: {sec.source_url}")
            refs.append({
                "type":     "section",
                "id":       sec.id,
                "passage":  sec.statutory_text[:150],
                "url":      sec.source_url,
                "verified": sec.is_authoritative,
            })

    if not findings and not sections:
        lines.append("No legal authorities retrieved.")

    lines.append(
        "\nWARNING: Sections not yet marked HUMAN_REVIEWED must be verified against "
        "the official published text before reliance."
    )
    return _label("\n".join(lines)), refs


def _s12_procedural_questions(ctx, _):
    qs   = ctx["procedural_qs"]
    snap = ctx["snapshot"]
    kq   = ctx["analysis"].key_questions if ctx["analysis"] else []

    lines = ["PROCEDURAL QUESTIONS IDENTIFIED BY AI\n"]

    if qs:
        for f in qs:
            lines.append(f"  • {f.content[:300]}")

    if kq:
        lines.append("\nKEY QUESTIONS FOR HUMAN REVIEWER (from analysis):")
        for q in kq[:8]:
            lines.append(f"  • {q[:200]}")

    if not qs and not kq:
        lines.append("No procedural questions identified.")

    return _label("\n".join(lines)), []


def _s13_missing_information(ctx, _):
    findings  = ctx["missing_info"]
    analysis  = ctx["analysis"]

    lines = ["MISSING INFORMATION AND UNRESOLVED MATTERS\n"]

    narrative = analysis.missing_information if analysis else ""
    if narrative:
        lines.append(narrative[:600])
        lines.append("")

    if findings:
        lines.append("AI-identified missing information items:")
        for f in findings:
            lines.append(f"  • {f.content[:250]}")

    if not narrative and not findings:
        lines.append(
            "No specific missing information was identified. "
            "This does not mean the case record is complete."
        )

    return _label("\n".join(lines)), []


def _s14_alternative_interpretations(ctx, _):
    counterargs = ctx["counterarguments"]
    exceptions  = ctx["exceptions"]

    lines = [
        "ALTERNATIVE INTERPRETATIONS AND COUNTERARGUMENTS\n",
        "Note: The AI considers counterarguments for both prosecution and defence "
        "symmetrically. These are analytical observations, not findings.\n",
    ]

    if counterargs:
        for f in counterargs:
            lines.append(f"  • {f.heading}")
            if f.prosecution_position:
                lines.append(f"    Prosecution: {f.prosecution_position[:200]}")
            if f.defence_position:
                lines.append(f"    Defence:     {f.defence_position[:200]}")
            lines.append(f"    Analysis: {f.content[:250]}")
            lines.append("")

    if exceptions:
        lines.append("APPLICABLE EXCEPTIONS / PROVISOS:")
        for f in exceptions:
            lines.append(f"  • {f.heading}: {f.content[:250]}")

    if not counterargs and not exceptions:
        lines.append("No alternative interpretations or exceptions identified.")

    return _label("\n".join(lines)), []


def _s15_suggested_questions(ctx, _):
    analysis = ctx["analysis"]
    kq       = analysis.key_questions if analysis else []
    qs       = ctx["procedural_qs"]

    lines = [
        "SUGGESTED QUESTIONS FOR HUMAN REVIEWER\n",
        "These questions are AI-generated based on gaps and inconsistencies "
        "in the current case record. They are suggestions only.\n",
    ]

    if kq:
        for i, q in enumerate(kq, 1):
            lines.append(f"  Q{i}. {q[:300]}")

    if qs:
        lines.append("\nAdditional procedural questions:")
        for f in qs:
            lines.append(f"  • {f.content[:200]}")

    if not kq and not qs:
        lines.append("No specific questions generated.")

    return _label("\n".join(lines)), []


def _s16_source_references(ctx, _):
    analysis  = ctx["analysis"]
    sections  = ctx["retrieved_sections"]
    refs      = []

    lines = ["SOURCE AND VERSION REFERENCES\n"]

    if analysis:
        lines.append(f"Analysis ID      : {analysis.id}")
        lines.append(f"Analysis version : v{analysis.version}")
        lines.append(f"LLM model        : {analysis.llm_model}")
        lines.append(f"Embedding model  : {analysis.embedding_model}")
        lines.append(f"Template version : {analysis.template_version}")
        lines.append(f"Generated at     : {analysis.completed_at}")
        lines.append(f"Sections retrieved: {analysis.sections_retrieved}\n")

    if sections:
        lines.append("Retrieved legal sections:")
        for sec in sections:
            vs = sec.get_verification_status_display()
            lines.append(
                f"  • {sec.act.code} s.{sec.section_number} — "
                f"{sec.heading} [{vs}]"
            )
            if sec.source_url:
                lines.append(f"    {sec.source_url}")
            if sec.access_date:
                lines.append(f"    Accessed: {sec.access_date}")
            refs.append({
                "type":     "section",
                "id":       sec.id,
                "passage":  "",
                "url":      sec.source_url,
                "verified": sec.is_authoritative,
            })

    lines.append(
        "\nVerification status key:\n"
        "  HUMAN_REVIEWED  — verified against official published text\n"
        "  EXTRACTED       — extracted but not yet independently verified\n"
        "  UNVERIFIED      — source not confirmed; do not treat as authoritative"
    )
    return _label("\n".join(lines)), refs


def _s17_ai_limitations(ctx, _):
    analysis    = ctx["analysis"]
    uncertainty = ctx["uncertainty"]

    lines = [
        "AI LIMITATIONS AND UNCERTAINTY STATEMENT\n",
        "MANDATORY DISCLAIMER:\n"
        "This report is AI-generated decision support produced by BNS-JDSS, "
        "an educational research prototype. It is NOT:\n"
        "  • A judicial order or judgment\n"
        "  • Legal advice\n"
        "  • A determination of guilt, innocence, or credibility\n"
        "  • A ruling on admissibility of evidence\n"
        "  • Suitable for use in actual legal proceedings without expert review\n",
    ]

    if analysis and analysis.uncertainty_statement:
        lines.append("AI uncertainty statement from analysis:")
        lines.append(analysis.uncertainty_statement[:800])
        lines.append("")

    if uncertainty:
        lines.append("Additional uncertainty findings:")
        for f in uncertainty:
            lines.append(f"  • {f.content[:250]}")

    lines.append(
        "\nAll findings in this report require review by a qualified legal professional. "
        "The AI has no knowledge of events after its training cutoff. "
        "Statutory provisions must be verified against the officially published text. "
        "No model output should be used as the sole basis for any legal decision."
    )
    return _label("\n".join(lines)), []


def _s18_reviewer_comments(ctx, _):
    """
    Section 18 is intentionally blank — for the human reviewer only.
    The generator leaves it empty; the reviewer fills it via the review API.
    """
    content = (
        "[THIS SECTION IS FOR HUMAN REVIEWER COMMENTS ONLY]\n\n"
        "This section is intentionally left blank by the AI report generator. "
        "The authorised reviewer should use this section to:\n"
        "  • Record any corrections to the AI-generated content\n"
        "  • Note findings that were accepted, rejected, or edited\n"
        "  • Document any additional observations\n"
        "  • Record the basis for any changes made\n\n"
        "To add reviewer comments, use: "
        "POST /api/reports/{report_id}/sections/18/review/"
    )
    return content, []


# ── HTML renderer ──────────────────────────────────────────────────────

def render_report_html(report, lang: str = "both") -> str:
    """
    Render a DecisionSupportReport as a standalone HTML document.
    Uses the Django template engine with a minimal built-in template.
    """
    from django.template import Template, Context
    from django.utils.html import escape

    sections = list(report.sections.order_by("section_number"))
    case     = report.case

    # Build template string
    tmpl = _HTML_TEMPLATE
    ctx  = {
        "report":   report,
        "case":     case,
        "sections": sections,
        "generated_at": report.generated_at.strftime("%d %B %Y %H:%M") if report.generated_at else "",
    }
    from django.utils.safestring import mark_safe
    from .pdf import cited_provisions_html, collect_cited_sections
    ctx["cited_html"] = mark_safe(cited_provisions_html(collect_cited_sections(report), lang))
    t = Template(tmpl)
    return t.render(Context(ctx))


_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Decision-Support Report — {{ report.report_title }}</title>
<style>
  body { font-family: Georgia, serif; max-width: 900px; margin: 40px auto; padding: 0 20px;
         color: #1a1a1a; line-height: 1.7; }
  .disclaimer-box { background: #fff3cd; border: 2px solid #ffc107; border-radius: 6px;
                    padding: 16px 20px; margin-bottom: 32px; }
  .disclaimer-box h2 { color: #856404; margin: 0 0 8px; font-size: 1rem; }
  h1 { font-size: 1.5rem; border-bottom: 2px solid #333; padding-bottom: 8px; }
  h2 { font-size: 1.1rem; color: #2c3e50; border-bottom: 1px solid #ccc;
       padding-bottom: 4px; margin-top: 40px; }
  .meta-table { width: 100%; border-collapse: collapse; margin-bottom: 24px; }
  .meta-table td { padding: 6px 12px; border: 1px solid #ddd; vertical-align: top; }
  .meta-table td:first-child { font-weight: bold; width: 200px; background: #f8f9fa; }
  .section { margin-bottom: 32px; }
  .section pre { white-space: pre-wrap; font-family: Georgia, serif; font-size: 0.95rem;
                 background: #f8f9fa; padding: 14px; border-left: 4px solid #007bff;
                 border-radius: 0 4px 4px 0; }
  .reviewed-badge { display: inline-block; background: #28a745; color: white;
                    font-size: 0.75rem; padding: 2px 8px; border-radius: 10px;
                    margin-left: 8px; }
  .pending-badge { display: inline-block; background: #6c757d; color: white;
                   font-size: 0.75rem; padding: 2px 8px; border-radius: 10px;
                   margin-left: 8px; }
  .judicial-box { background: #d1ecf1; border: 2px solid #17a2b8; border-radius: 6px;
                  padding: 16px 20px; margin-top: 40px; }
  .judicial-box h2 { color: #0c5460; }
  .cite-ref { font-weight: bold; margin-top: 14px; }
  .cite-tbl td { vertical-align: top; }
  .hi { font-family: 'Noto Sans Devanagari', 'Nirmala UI', 'Mangal', sans-serif; }
  table { border-collapse: collapse; width: 100%; }
  td, th { border: 1px solid #ccc; padding: 6px; }
  .small { font-size: 0.8rem; color: #555; }
  .footer { margin-top: 60px; padding-top: 16px; border-top: 1px solid #ccc;
            font-size: 0.8rem; color: #6c757d; }
</style>
</head>
<body>

<div class="disclaimer-box">
  <h2>⚠  AI-GENERATED DECISION SUPPORT — NOT A JUDICIAL ORDER  ⚠</h2>
  <p style="margin:0">{{ report.ai_disclaimer }}</p>
</div>

<h1>{{ report.report_title }}</h1>

<table class="meta-table">
  <tr><td>Case Number</td><td>{{ case.case_number }}</td></tr>
  <tr><td>Case Title</td><td>{{ case.title }}</td></tr>
  <tr><td>Report Version</td><td>v{{ report.version }}</td></tr>
  <tr><td>Report Status</td><td>{{ report.get_status_display }}</td></tr>
  <tr><td>Stage at Report</td><td>{{ report.stage_at_report }}</td></tr>
  <tr><td>Generated At</td><td>{{ generated_at }}</td></tr>
  {% if report.reviewed_by %}<tr><td>Reviewed By</td><td>{{ report.reviewed_by.username }}</td></tr>{% endif %}
</table>

{% for section in sections %}
<div class="section">
  <h2>
    §{{ section.section_number }}. {{ section.section_title }}
    {% if section.status == "ACCEPTED" or section.status == "EDITED" %}
      <span class="reviewed-badge">{{ section.get_status_display }}</span>
    {% else %}
      <span class="pending-badge">{{ section.get_status_display }}</span>
    {% endif %}
  </h2>
  <pre>{{ section.active_content }}</pre>
  {% if section.reviewer_note %}
  <p><strong>Reviewer note:</strong> {{ section.reviewer_note }}</p>
  {% endif %}
</div>
{% endfor %}

{{ cited_html }}
{% if report.judicial_decision %}
<div class="judicial-box">
  <h2>Actual Judicial Decision (Recorded by Authorised Reviewer)</h2>
  <p><strong>Recorded by:</strong> {{ report.judicial_decision_recorded_by.username }}
     at {{ report.judicial_decision_recorded_at }}</p>
  <p>{{ report.judicial_decision }}</p>
  <p><em>This section records the actual court decision and is completely separate
  from the AI-generated report content above.</em></p>
</div>
{% endif %}

<div class="footer">
  <p>Generated by BNS-JDSS (Bharatiya Nyaya Sanhita Judicial Decision Support System) —
  educational research prototype. This document is not a judicial order, legal advice,
  or determination of guilt, innocence, or admissibility. All AI-generated content
  requires review by a qualified legal professional.</p>
</div>

</body>
</html>"""
