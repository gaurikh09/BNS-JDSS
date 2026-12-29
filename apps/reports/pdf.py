"""
reports.pdf
-----------
PDF export of a DecisionSupportReport.

Engine: PyMuPDF's HTML "Story" (MuPDF with HarfBuzz). ReportLab and xhtml2pdf
do not shape Devanagari (conjuncts and matras come out broken), so they are
not used for this export. Noto Sans and Noto Sans Devanagari (SIL OFL 1.1)
are bundled in static/fonts/ and embedded in the PDF.

Content: disclaimer, case metadata, the 18 report sections (reviewed text
where a reviewer edited it), reviewer notes, a bilingual "Cited provisions"
block (English text and the official Hindi text from the database, never
machine-translated), and the separately recorded judicial decision.

`lang` controls the cited-provisions block: "both" (default), "en" or "hi".
The narrative of the report stays in English.
"""
import io
from html import escape
from pathlib import Path

from django.conf import settings

FONT_DIR = Path(settings.BASE_DIR) / "static" / "fonts"
LANGS = ("both", "en", "hi")

# No background colours: MuPDF Story repaints a box background from an
# earlier page at the top of later pages, so boxes use borders only.
_CSS = """
@font-face {font-family: 'Noto Sans'; src: url(NotoSans-Regular.ttf);}
@font-face {font-family: 'Noto Sans'; font-weight: bold; src: url(NotoSans-Bold.ttf);}
@font-face {font-family: 'Noto Sans Devanagari'; src: url(NotoSansDevanagari-Regular.ttf);}
@font-face {font-family: 'Noto Sans Devanagari'; font-weight: bold; src: url(NotoSansDevanagari-Bold.ttf);}
body {font-family: 'Noto Sans', 'Noto Sans Devanagari'; font-size: 9pt; line-height: 1.35; color: #1a1a1a;}
.hi {font-family: 'Noto Sans Devanagari', 'Noto Sans'; font-size: 9.5pt; line-height: 1.5;}
h1 {font-size: 15pt; margin: 6pt 0;}
h2 {font-size: 11pt; color: #2c3e50; margin: 12pt 0 3pt 0;}
h3 {font-size: 10pt; margin: 8pt 0 2pt 0;}
.warn {border: 1.5pt solid #ffc107; padding: 6pt; margin-bottom: 8pt;}
.warn b {color: #856404;}
.small {font-size: 7.5pt; color: #555555;}
table {border-collapse: collapse; width: 100%;}
td, th {border: 0.5pt solid #cccccc; padding: 3pt; vertical-align: top; text-align: left;}
td.k {font-weight: bold; width: 28%;}
th {font-weight: bold;}
.judicial {border: 1.5pt solid #17a2b8; padding: 6pt; margin-top: 10pt;}
.cite-ref {font-weight: bold; margin-top: 8pt;}
"""

SIDE_BY_SIDE_MAX = 1100  # characters per language
MAX_PAGES = 300
NOT_AVAILABLE_HI = "Hindi text not available (flagged for review)"


def _t(text) -> str:
    """Escape text and keep line breaks."""
    return escape(str(text or "")).replace("\n", "<br/>")


def collect_cited_sections(report):
    """Distinct cited sections of a report, in order of first citation."""
    from apps.legal_sources.bilingual import sections_by_ids
    ids = []
    for sec in report.sections.order_by("section_number"):
        for ref in (sec.source_refs or []):
            if isinstance(ref, dict) and ref.get("type") == "section" and ref.get("id") is not None:
                ids.append(ref["id"])
    return sections_by_ids(ids)


def cited_provisions_html(sections, lang: str = "both") -> str:
    """Bilingual 'Cited provisions' block as HTML (used by the PDF and HTML export)."""
    lang = lang if lang in LANGS else "both"
    if not sections:
        return ""
    out = ["<h2>Cited provisions"
           + (" / <span class='hi'>उद्धृत प्रावधान</span>" if lang != "en" else "") + "</h2>",
           "<p class='small'>English text is authoritative. The Hindi text is the official "
           "Gazette text stored in the database (OCR-extracted, not machine-translated; "
           "about 1 word in 100 may be wrong).</p>"]
    for s in sections:
        out.append(f"<div class='cite-ref'>{_t(s['reference'])} &#8212; {_t(s['heading'])}</div>")
        en = f"<b>English</b><br/>{_t(s['text_en'])}"
        if s["hindi_available"]:
            hi = (f"<b class='hi'>हिंदी</b><br/><span class='hi'><b>{_t(s['title_hi'])}</b><br/>"
                  f"{_t(s['text_hi'])}</span>")
        else:
            hi = f"<span class='small'>{NOT_AVAILABLE_HI}</span>"
        if lang == "both":
            # A table row cannot break across pages, so only short provisions go
            # side by side; long ones are stacked (English, then Hindi).
            if len(s["text_en"]) <= SIDE_BY_SIDE_MAX and len(s["text_hi"]) <= SIDE_BY_SIDE_MAX:
                out.append(f"<table><tr><td width='50%'>{en}</td><td width='50%'>{hi}</td></tr></table>")
            else:
                out.append(f"<p>{en}</p><p>{hi}</p>")
        elif lang == "en":
            out.append(f"<table><tr><td>{en}</td></tr></table>")
        else:
            out.append(f"<table><tr><td>{hi}</td></tr></table>")
    return "\n".join(out)


def _report_html(report, lang: str) -> str:
    case = report.case
    meta = [
        ("Case Number", case.case_number),
        ("Case Title", case.title),
        ("Report Version", f"v{report.version}"),
        ("Report Status", report.get_status_display()),
        ("Stage at Report", report.stage_at_report or ""),
        ("Generated At", report.generated_at.strftime("%d %B %Y %H:%M") if report.generated_at else ""),
    ]
    if report.reviewed_by:
        meta.append(("Reviewed By", report.reviewed_by.username))
    parts = [
        "<div class='warn'><p align='center'><b>AI-GENERATED DECISION SUPPORT &#8212; NOT A JUDICIAL ORDER</b></p>"
        f"<p>{_t(report.ai_disclaimer)}</p></div>",
        f"<h1>{_t(report.report_title or 'Decision-Support Report')}</h1>",
        "<table>" + "".join(f"<tr><td class='k'>{_t(k)}</td><td>{_t(v)}</td></tr>" for k, v in meta) + "</table>",
    ]
    for sec in report.sections.order_by("section_number"):
        parts.append(f"<h2>&#167;{sec.section_number}. {_t(sec.section_title)} "
                     f"<span class='small'>[{_t(sec.get_status_display())}]</span></h2>")
        content = sec.active_content or "(empty)"
        for chunk in content.split("\n\n"):
            if chunk.strip():
                parts.append(f"<p>{_t(chunk)}</p>")
        if sec.reviewer_note:
            parts.append(f"<p class='small'><b>Reviewer note:</b> {_t(sec.reviewer_note)}</p>")
    parts.append(cited_provisions_html(collect_cited_sections(report), lang))
    if report.judicial_decision:
        who = getattr(report.judicial_decision_recorded_by, "username", "") or ""
        parts.append(
            "<div class='judicial'><h2>Actual Judicial Decision (recorded by authorised reviewer)</h2>"
            f"<p class='small'>Recorded by {_t(who)} at {_t(report.judicial_decision_recorded_at or '')}</p>"
            f"<p>{_t(report.judicial_decision)}</p>"
            "<p class='small'>This records the actual court decision and is separate from the "
            "AI-generated content above.</p></div>")
    parts.append("<p class='small'>Generated by BNS-JDSS, an educational research prototype. This document "
                 "is not a judicial order, legal advice, or a determination of guilt, innocence, or "
                 "admissibility. All AI-generated content requires review by a qualified legal professional.</p>")
    return "<html><body>" + "\n".join(parts) + "</body></html>"


def render_report_pdf(report, lang: str = "both") -> bytes:
    import fitz
    lang = lang if lang in LANGS else "both"
    story = fitz.Story(html=_report_html(report, lang), user_css=_CSS, archive=fitz.Archive(str(FONT_DIR)))
    buf = io.BytesIO()
    writer = fitz.DocumentWriter(buf)
    mediabox = fitz.paper_rect("a4")
    where = mediabox + (51, 45, -51, -57)
    more, n_pages = 1, 0
    while more and n_pages < MAX_PAGES:
        n_pages += 1
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()

    doc = fitz.open("pdf", buf.getvalue())
    footer = f"{report.case.case_number} - report v{report.version} - AI-GENERATED DECISION SUPPORT"
    font = fitz.Font(fontfile=str(FONT_DIR / "NotoSans-Regular.ttf"))
    for i, page in enumerate(doc, start=1):
        label = f"Page {i} of {len(doc)}"
        page.insert_text((51, 818), footer, fontname="NotoSans", fontfile=str(FONT_DIR / "NotoSans-Regular.ttf"),
                         fontsize=7.5, color=(0.45, 0.45, 0.45))
        page.insert_text((page.rect.width - 51 - font.text_length(label, fontsize=7.5), 818), label,
                         fontname="NotoSans", fontfile=str(FONT_DIR / "NotoSans-Regular.ttf"),
                         fontsize=7.5, color=(0.45, 0.45, 0.45))
    try:
        doc.subset_fonts()  # needs fontTools; keeps the file small
    except Exception:
        pass
    doc.set_metadata({"title": f"Decision-Support Report - {report.report_title}",
                      "author": "BNS-JDSS (AI-generated decision support)"})
    return doc.tobytes(garbage=3, deflate=True)
