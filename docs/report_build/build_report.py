"""
Build the college project report (DOCX) for BNS-JDSS.

    .venv\\Scripts\\python.exe docs\\report_build\\make_diagrams.py
    .venv\\Scripts\\python.exe docs\\report_build\\build_report.py

Output: docs/BNS-JDSS_Project_Report.docx
All figures in the text are measured results already reported in
research_paper.tex, TASKS.md and the evaluation scripts.
Fields in [square brackets] must be filled in by the team.
"""
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "docs" / "report_assets"
OUT = ROOT / "docs" / "BNS-JDSS_Project_Report.docx"

NAVY = RGBColor(0x0F, 0x29, 0x42)

TEAM = [("Aryan Gupta", "2415800019"), ("Gauri Khandelwal", "2415800033"),
        ("Ayush Agrawal", "2415800024"), ("Devang Mittal", "2415800030")]
GUIDE = "Dr. Rahul Moriwal"
GUIDE_DESIG = "Assistant Professor, CEA"
UNI = "GLA University, Mathura"
DEPT = "Department of Computer Engineering & Applications (CEA)"
PROGRAM = "Bachelor of Technology in Computer Science & Engineering (Hons.)"
SESSION = "Academic Session: 2026–2027"

doc = Document()
fig_no = [0]
tab_no = [0]
figures, tables = [], []


# ── helpers ──────────────────────────────────────────────────────────
def setup_styles():
    st = doc.styles["Normal"]
    st.font.name = "Times New Roman"
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    st.font.size = Pt(12)
    pf = st.paragraph_format
    pf.line_spacing = 1.45
    pf.space_after = Pt(6)
    for name, size in (("Heading 1", 16), ("Heading 2", 14), ("Heading 3", 12)):
        h = doc.styles[name]
        h.font.name = "Times New Roman"
        h.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
        h.font.size = Pt(size)
        h.font.bold = True
        h.font.color.rgb = NAVY
        # Heading styles use theme fonts (Calibri Light), which override font.name
        rf = h.element.rPr.rFonts
        for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            if rf.get(qn(a)) is not None:
                del rf.attrib[qn(a)]
        rf.set(qn("w:ascii"), "Times New Roman")
        rf.set(qn("w:hAnsi"), "Times New Roman")
        h.paragraph_format.space_before = Pt(12)
        h.paragraph_format.space_after = Pt(6)
        h.paragraph_format.keep_with_next = True
    h1 = doc.styles["Heading 1"]
    border(h1.element.get_or_add_pPr(), "bottom", "2E5C9A", 12, 4)
    h1.paragraph_format.space_after = Pt(12)
    from docx.enum.style import WD_STYLE_TYPE
    tt = doc.styles.add_style("TOC Title", WD_STYLE_TYPE.PARAGRAPH)
    tt.base_style = h1
    ol = OxmlElement("w:outlineLvl"); ol.set(qn("w:val"), "9")
    tt.element.get_or_add_pPr().append(ol)
    for s in doc.sections:
        s.top_margin = Cm(2.5)
        s.bottom_margin = Cm(2.5)
        s.left_margin = Cm(3.0)
        s.right_margin = Cm(2.0)


def field(paragraph, instr, result="Right-click and choose Update Field."):
    r = paragraph.add_run()
    b = OxmlElement("w:fldChar"); b.set(qn("w:fldCharType"), "begin")
    t = OxmlElement("w:instrText"); t.set(qn("xml:space"), "preserve"); t.text = instr
    s = OxmlElement("w:fldChar"); s.set(qn("w:fldCharType"), "separate")
    x = OxmlElement("w:t"); x.text = result
    e = OxmlElement("w:fldChar"); e.set(qn("w:fldCharType"), "end")
    for el in (b, t, s, x, e):
        r._r.append(el)
    return r


def border(pPr, side, color, sz=8, space=1):
    bd = pPr.find(qn("w:pBdr"))
    if bd is None:
        bd = OxmlElement("w:pBdr"); pPr.append(bd)
    el = OxmlElement(f"w:{side}")
    el.set(qn("w:val"), "single"); el.set(qn("w:sz"), str(sz))
    el.set(qn("w:space"), str(space)); el.set(qn("w:color"), color)
    bd.append(el)


def set_numbering(section, fmt, start):
    pg = section._sectPr.find(qn("w:pgNumType"))
    if pg is None:
        pg = OxmlElement("w:pgNumType"); section._sectPr.insert_element_before(pg, "w:cols", "w:formProt", "w:vAlign", "w:noEndnote", "w:titlePg", "w:textDirection", "w:bidi", "w:rtlGutter", "w:docGrid", "w:printerSettings")
    pg.set(qn("w:fmt"), fmt)
    if start is not None:
        pg.set(qn("w:start"), str(start))


def header_footer(section):
    section.header.is_linked_to_previous = False
    section.footer.is_linked_to_previous = False
    hp = section.header.paragraphs[0]
    for r in list(hp.runs):
        r._r.getparent().remove(r._r)
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    hp.paragraph_format.space_after = Pt(0)
    run(hp, "BNS-JDSS: AI-Powered Judicial Decision Support System", italic=True, size=9,
        color=RGBColor(0x7F, 0x7F, 0x7F))
    border(hp._p.get_or_add_pPr(), "bottom", "BFBFBF", 4, 1)
    fp = section.footer.paragraphs[0]
    for r in list(fp.runs):
        r._r.getparent().remove(r._r)
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    field(fp, "PAGE", "1").font.size = Pt(10)


def blank_header_footer(section):
    section.header.is_linked_to_previous = False
    section.footer.is_linked_to_previous = False


def h1f(text, first=False, toc=False):
    if not first:
        doc.add_page_break()
    if toc:
        return doc.add_paragraph(text, style="TOC Title")
    return doc.add_heading(text, level=1)


def para(text="", bold=False, italic=False, size=None, align=None, after=None, style=None):
    p = doc.add_paragraph(style=style)
    if text:
        r = p.add_run(text)
        r.bold, r.italic = bold, italic
        if size:
            r.font.size = Pt(size)
    if align is not None:
        p.alignment = align
    else:
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    if after is not None:
        p.paragraph_format.space_after = Pt(after)
    return p


def rich(parts):
    """parts: list of (text, bold) tuples."""
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    for t, b in parts:
        p.add_run(t).bold = b
    return p


def bullets(items, style="List Bullet"):
    for it in items:
        p = doc.add_paragraph(style=style)
        p.paragraph_format.space_after = Pt(2)
        if isinstance(it, tuple):
            p.add_run(it[0]).bold = True
            p.add_run(it[1])
        else:
            p.add_run(it)


def numbered(items):
    """Numbers written as text, so each list starts at 1."""
    for i, it in enumerate(items, 1):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.left_indent = Cm(0.9)
        p.paragraph_format.first_line_indent = Cm(-0.6)
        p.paragraph_format.space_after = Pt(2)
        p.add_run(f"{i}. {it}")


_first_h1 = [True]


def h1(text):
    # The body section already starts on a new page
    if not _first_h1[0]:
        doc.add_page_break()
    _first_h1[0] = False
    doc.add_heading(text, level=1)


def h2(text):
    doc.add_heading(text, level=2)


def h3(text):
    doc.add_heading(text, level=3)


def seq_caption(p, label, n, caption, bold=False, italic=False):
    run(p, f"{label} ", bold, 10, None, italic)
    fr = field(p, f"SEQ {label} \\* ARABIC", str(n))
    fr.bold, fr.italic, fr.font.size = bold, italic, Pt(10)
    run(p, f": {caption}", bold, 10, None, italic)


def table(header, rows, caption, widths=None, font=10):
    tab_no[0] += 1
    cap = f"Table {tab_no[0]}: {caption}"
    tables.append(cap)
    c = para("", align=WD_ALIGN_PARAGRAPH.CENTER, after=2)
    seq_caption(c, "Table", tab_no[0], caption, bold=True)
    c.paragraph_format.keep_with_next = True
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(header):
        cell = t.rows[0].cells[i]
        cell.text = ""
        r = cell.paragraphs[0].add_run(h)
        r.bold = True
        r.font.size = Pt(font)
        shade(cell, "DCE3EE")
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = ""
            r = cells[i].paragraphs[0].add_run(str(v))
            r.font.size = Pt(font)
    for row in t.rows:
        for cell in row.cells:
            for p in cell.paragraphs:
                p.paragraph_format.line_spacing = 1.0
                p.paragraph_format.space_after = Pt(1)
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    if widths:
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
    para("", after=4)
    return t


def shade(cell, hex_):
    tcPr = cell._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), hex_)
    tcPr.append(sh)


def figure(path, caption, width_cm=15.5):
    fig_no[0] += 1
    cap = f"Figure {fig_no[0]}: {caption}"
    figures.append(cap)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(str(path), width=Cm(width_cm))
    c = para("", align=WD_ALIGN_PARAGRAPH.CENTER, after=10)
    seq_caption(c, "Figure", fig_no[0], caption, italic=True)


def centered(text, size=12, bold=False, after=4, italic=False):
    return para(text, bold=bold, size=size, italic=italic, align=WD_ALIGN_PARAGRAPH.CENTER, after=after)


# ── front matter ─────────────────────────────────────────────────────
TITLE = ("BNS-JDSS: An AI-Powered Judicial Decision Support System for Indian "
         "Criminal Law under the Bharatiya Nyaya Sanhita, 2023")
NAMES = ", ".join(n for n, _ in TEAM[:-1]) + " and " + TEAM[-1][0]


def run(p, text, bold=False, size=None, color=None, italic=False):
    r = p.add_run(text)
    r.bold, r.italic = bold, italic
    if size:
        r.font.size = Pt(size)
    if color is not None:
        r.font.color.rgb = color
    return r


def tp(parts, after=0, before=0):
    """Centred title-page paragraph; parts = [(text, bold, size, navy)]."""
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.line_spacing = 1.15
    for t, bold, size, navy in parts:
        run(p, t, bold, size, NAVY if navy else None)
    return p


def title_page():
    tp([("PROJECT REPORT", True, 14, False)], after=14, before=24)
    tp([("ON", True, 14, False)], after=14)
    tp([(TITLE, True, 16, True)], after=14)
    lp = doc.add_paragraph()
    lp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    lp.paragraph_format.space_after = Pt(14)
    lp.add_run().add_picture(str(ASSETS / "gla_logo.jpg"), width=Inches(2.8))
    tp([("Submitted in partial fulfillment of the requirements for the award of the degree of",
         False, 12, False)])
    tp([(PROGRAM, False, 12, False)], after=14)
    tp([("Submitted By:", True, 12, True)], after=4)
    for name, roll in TEAM:
        tp([(name, True, 12, False), (f" – {roll}", False, 12, False)])
    tp([("Under the Supervision of:", False, 12, False)], before=14)
    tp([(f"{GUIDE},", False, 12, False)], after=4)
    tp([("Project Mentor", False, 12, False)])
    tp([(GUIDE_DESIG, False, 12, False)], after=14)
    tp([(DEPT, False, 12, True)])
    tp([(f"{UNI}, Uttar Pradesh – 281406, India", False, 12, True)])
    tp([(SESSION, False, 12, True)])


def certificate():
    h1f("Certificate", first=True)
    para(f"This is to certify that the project report entitled “{TITLE}” is a bonafide record of "
         f"the work carried out by {NAMES}, students of Bachelor of Technology (Hons) in Computer "
         f"Science and Engineering, {UNI}, under the guidance and supervision of {GUIDE}, {DEPT}.")
    para("The project builds a web-based decision-support system for criminal cases under the "
         "Bharatiya Nyaya Sanhita, Bharatiya Nagarik Suraksha Sanhita and Bharatiya Sakshya "
         "Adhiniyam. It retrieves relevant provisions, extracts and compares the claims of both "
         "parties, and drafts a report that a human reviewer must accept, reject or edit.")
    para("This certificate is subject to verification and approval by the project mentor.")
    para("")
    for t, b in (("___________________________", False), ("PROJECT MENTOR", True),
                 (GUIDE, False), ("Assistant Professor, GLA University, Mathura", False)):
        para(t, bold=b, align=WD_ALIGN_PARAGRAPH.LEFT, after=0)


def declaration():
    h1f("Declaration")
    para(f"We hereby declare that the project report entitled “{TITLE}” presents the work carried "
         f"out by us under the guidance of {GUIDE}. The report is based on our implementation, "
         "testing and analysis. Published studies, datasets and technical resources used in the "
         "project are acknowledged in the references. All case data used in this project is "
         "synthetic, and no real case records or personal data of real persons were used.")
    para("We take collective responsibility for the authenticity and accuracy of the work "
         "presented. The declarations concerning originality and prior submission are to be "
         "confirmed by all members before signing.")
    for _ in range(3):
        para("")
    t = doc.add_table(rows=4, cols=2)
    for i, (n, r) in enumerate(TEAM):
        cell = t.rows[(i // 2) * 2 + 1].cells[i % 2]
        cell.text = ""
        cell.paragraphs[0].add_run(f"{n} ({r})")
        cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.LEFT
        cell.paragraphs[0].paragraph_format.space_after = Pt(0)
        top = t.rows[(i // 2) * 2].cells[i % 2]
        top.text = ""
        top.paragraphs[0].add_run("_" * 30)
        top.paragraphs[0].paragraph_format.space_before = Pt(30)
        top.paragraphs[0].paragraph_format.space_after = Pt(0)


def acknowledgement():
    h1f("Acknowledgement")
    rich([("We thank our project mentor, ", False), (GUIDE, True),
          (", for his guidance, review and encouragement "
           "throughout this project. His advice shaped the scope of the work, in particular the "
           "decision to keep every AI output advisory and open to human review.", False)])
    rich([("We also thank ", False), ("Dr. Ruby Panwar", True),
          (", Course Coordinator, who reviewed and approved our project "
           "proposal and coordinated the course. We are grateful for her support and timely guidance.", False)])
    para(f"We thank the faculty of the {DEPT}, {UNI}, for the facilities and support provided, "
         "and our classmates for testing the application and giving feedback. We also "
         "acknowledge the public sources this work depends on: the official texts of the three "
         "new criminal law Acts and the open-source software and models listed in this report.")


def load_hindi_report():
    """Per-act Hindi import counts, read from the validation JSON at build time."""
    import json
    rep = json.loads((ROOT / "data" / "validation" / "hindi_import_report.json").read_text(encoding="utf-8"))
    rows, tot = [], dict(pages=0, eng=0, verified=0, needs_review=0, missing=0, unmatched=0)
    share, verd = [], {}
    for a in rep["acts"]:
        c = a["counts"]
        rows.append([a["act"], str(a["pages"]), str(a["english_count"]), str(c["verified"]),
                     str(c["needs_review"]), str(c["missing"]), str(c["unmatched"])])
        tot["pages"] += a["pages"]; tot["eng"] += a["english_count"]
        for k in ("verified", "needs_review", "missing", "unmatched"):
            tot[k] += c[k]
        share.append((a["act"], c["needs_review"], a["english_count"]))
        for k, v in a["probe"]["verdicts"].items():
            verd[k] = verd.get(k, 0) + v
    ocr = sum(sum(a["methods"].values()) for a in rep["acts"])
    assert ocr == tot["pages"], "not every page went through OCR"
    rows.append(["Total", str(tot["pages"]), str(tot["eng"]), str(tot["verified"]),
                 str(tot["needs_review"]), str(tot["missing"]), str(tot["unmatched"])])
    out = dict(rows=rows, pages=tot["pages"], total=tot["eng"], verified=tot["verified"],
               needs_review=tot["needs_review"],
               verified_pct=f"{100 * tot['verified'] / tot['eng']:.1f}",
               review_pct=f"{100 * tot['needs_review'] / tot['eng']:.1f}",
               share=share, spot=None,
               share_text="; ".join(f"{n} {r} of {e} ({100 * r / e:.0f}%)" for n, r, e in share),
               probe_text=" and ".join(f"{v} pages '{k}'" for k, v in sorted(verd.items(), key=lambda x: -x[1])))
    sp = ROOT / "data" / "validation" / "hindi_spot_check_score.json"
    if sp.exists():
        s = json.loads(sp.read_text(encoding="utf-8"))
        if "word_accuracy" in s:
            out["spot"] = dict(sections=s["sections"], passed=s["passed"], words=s["words_checked"],
                               word_errors=s["word_errors"], acc=f"{100 * s['word_accuracy']:.2f}")
    return out

def abstract():
    h1f("Abstract")
    para("On 1 July 2024 three new laws, the Bharatiya Nyaya Sanhita (BNS), the Bharatiya Nagarik "
         "Suraksha Sanhita (BNSS) and the Bharatiya Sakshya Adhiniyam (BSA), replaced the Indian "
         "Penal Code, the Code of Criminal Procedure and the Indian Evidence Act. Section numbers, "
         "definitions and procedures changed, and practitioners must now find provisions in "
         "unfamiliar texts.")
    para("This project builds BNS-JDSS, a web-based decision-support system that follows a criminal "
         "case through its stages. Prosecution and defence counsel register a case, upload "
         "documents, record evidence and witnesses, and file submissions. The system extracts the "
         "claims of each side with a local large language model (LLM), checks every cited section "
         "against a knowledge base of all 1,059 sections of the three Acts, labels contradictions "
         "between the two sides, retrieves the relevant provisions with a hybrid BM25 and dense "
         "retriever, and drafts an 18-section decision-support report. A human reviewer accepts, "
         "rejects or edits every AI finding; the system never decides guilt or innocence, and the "
         "judicial decision is stored apart from AI content. Every change is written to an "
         "append-only audit log.")
    para("The backend uses Django 5 and Django REST Framework with 37 data models and 91 API "
         "routes; the frontend has 17 application pages and a landing page. On a held-out set of "
         "34 English queries, hybrid retrieval over 1,800-character windows reaches a Mean "
         "Reciprocal Rank (MRR) of 0.855 and Recall@5 of 1.00, against 0.618 for BM25 alone; a "
         "cross-encoder re-ranker raises held-out MRR to 0.902. A glossary of 43 Hindi legal "
         "concepts raises MRR on romanised Hindi queries from 0.104 to 0.610. A full search takes "
         "0.35–0.39 s on a laptop GPU, and a case analysis with qwen2.5 7B takes 82–211 s. The "
         "system passes 710 automated tests. The benchmarks are small and written by the authors, "
         "so these figures are indicative.")
    hi = load_hindi_report()
    para("The official Hindi text of the three Acts was added to the knowledge base by OCR, "
         f"because the Hindi PDFs are scanned images: {hi['verified']} of {hi['total']} sections "
         f"passed automatic checks and {hi['needs_review']} are flagged for review. Retrieval over "
         "Indexing this text did not measurably change retrieval accuracy (Section 6.2).")
    para("Keywords: Bharatiya Nyaya Sanhita, legal AI, retrieval-augmented generation, hybrid "
         "retrieval, judicial decision support, Django, large language models.", italic=True)


def contents():
    h1f("Table of Contents", toc=True)
    p = doc.add_paragraph()
    field(p, 'TOC \\o "1-2" \\h \\z \\u', "Update field to build the table of contents.")
    h1f("List of Figures")
    p = doc.add_paragraph()
    field(p, 'TOC \\h \\z \\c "Figure"', "Update field to build the list of figures.")
    h1f("List of Tables")
    p = doc.add_paragraph()
    field(p, 'TOC \\h \\z \\c "Table"', "Update field to build the list of tables.")


# ── chapters ─────────────────────────────────────────────────────────
def ch1():
    h1("Chapter 1: Introduction")
    h2("1.1 Background")
    para("The Indian criminal justice system was rebuilt in 2023. The BNS (358 sections) replaced "
         "the Indian Penal Code of 1860, the BNSS (531 sections) replaced the Code of Criminal "
         "Procedure, and the BSA (170 sections) replaced the Indian Evidence Act. The new laws came "
         "into force on 1 July 2024. Offences were renumbered (for example, theft is now BNS "
         "s.303), some were redefined, and new procedures were added, such as BNSS s.530, which "
         "allows trials, inquiries and proceedings to be held in electronic mode.")
    para("Lawyers, judges and students must now work with texts they do not yet know well, while "
         "the volume of case material stays large. AI tools can help find provisions and organise "
         "arguments, but in a legal setting they must not invent law, must not treat allegations "
         "as facts, and must not replace the judge.")
    h2("1.2 Problem Statement")
    para("There is no open system that follows a criminal case under the new Sanhitas from "
         "registration to a reviewed decision-support report, that grounds every legal statement "
         "in the statutory text, gives both parties the same depth of analysis, and keeps a human "
         "in control of every AI output. General chatbots answer legal questions without checking "
         "citations against the Acts, and they do not keep the evidence, witnesses and arguments "
         "of a case together.")
    h2("1.3 Objectives")
    numbered([
        "Build a legal knowledge base of all sections of the BNS, BNSS and BSA from the official "
        "texts, with a verification status on every section.",
        "Build a hybrid retrieval pipeline (keyword and semantic) that finds the relevant "
        "provision for queries in English, romanised Hindi and Devanagari, and measure it.",
        "Model the workflow of a criminal case: registration, documents, evidence, witnesses, "
        "submissions of both parties, stages and procedural events.",
        "Use an LLM to extract claims, verify citations, label contradictions and draft a "
        "source-cited case analysis and an 18-section report, with safeguards against "
        "hallucination and prompt injection.",
        "Provide human review of every AI output, role-based access, versioning and an "
        "append-only audit trail.",
        "Build annotation datasets (named entities, contradictions, retrieval benchmark) in "
        "which machine labels and reviewer labels are kept apart.",
    ])
    h2("1.4 Scope")
    para("BNS-JDSS is an educational research prototype. It supports the analysis of a case; it "
         "does not conduct a trial or produce a binding order. All demonstration cases are "
         "synthetic. The system runs on a single machine with a local LLM, so no case data leaves "
         "the machine.")
    h2("1.5 Organisation of the Report")
    para("Chapter 2 reviews related work and existing datasets. Chapter 3 lists the requirements. "
         "Chapter 4 describes the design, Chapter 5 the implementation, and Chapter 6 the datasets "
         "we built. Chapter 7 covers testing and measured results, Chapter 8 shows the user "
         "interface, and Chapter 9 gives the conclusion, the limitations and future work.")


def ch2():
    h1("Chapter 2: Literature Review")
    h2("2.1 Legal Judgment Prediction")
    para("Early work predicted court outcomes from case text, for example decisions of the European "
         "Court of Human Rights [10]. In India, the ILDC corpus supports court judgment prediction "
         "with explanation for Supreme Court cases [11]. Predicting outcomes raises ethical "
         "concerns, and BNS-JDSS deliberately does not predict guilt or innocence; it organises "
         "arguments and law for a human decision-maker.")
    h2("2.2 Legal Language Models and Benchmarks")
    para("Legal-BERT [12] and models pre-trained on Indian legal text [13] adapt language models to "
         "legal vocabulary. Benchmarks such as LexGLUE [3] and LegalBench [4] measure legal "
         "understanding and reasoning, mostly for US and European law.")
    h2("2.3 Retrieval-Augmented Generation")
    para("Retrieval-augmented generation (RAG) supplies retrieved passages to a generator so that "
         "answers can be grounded in sources [8]. Dense passage retrieval [9] learns query and "
         "passage embeddings; BM25 [5] remains a strong keyword baseline. A replication of DPR found "
         "that a dense–sparse hybrid retrieved better than either alone on open-domain question "
         "answering [14]. We use BGE-M3 [7], a multilingual embedding model, with FAISS [6] for "
         "vector search.")
    h2("2.4 Decision Support in Courts")
    para("Hildebrandt argues that statistical legal AI differs from legal reasoning and its output "
         "should not be mistaken for law [15]. In India, the Supreme Court launched SUPACE in April "
         "2021 to help judges with legal research [16]. Public descriptions of SUPACE do not mention "
         "support for the 2023 Sanhitas.")
    h2("2.5 Existing Datasets for the New Criminal Laws")
    para("A search in 2026 found several public resources (Table 1). Statutory text of the three "
         "Acts is already available in structured form, and mappings from the old codes exist. "
         "We did not find a public retrieval benchmark for the Sanhitas with Hindi and romanised "
         "Hindi queries, nor a dataset of prosecution–defence claim pairs labelled for "
         "contradiction. This search was not exhaustive.")
    table(["Resource", "What it contains", "Difference from this work"], [
        ["GSMS-B/indian-legal-sections-bns-bnss-bsa-2023 (Hugging Face)",
         "Sections of BNS, BNSS, BSA with chapter and title", "Text only; no queries or labels"],
        ["GSMS-B/indian-legal-knowledge-base-json", "12,174 sections of 102 statutes",
         "Text only"],
        ["kanoonhq/open-laws", "Bare acts, footnotes, IPC↔BNS, CrPC↔BNSS, IEA↔BSA mappings",
         "Mappings, no retrieval benchmark"],
        ["newlaws.in, NyayaLLM-Dataset", "Old-to-new section mappings and Q&A", "No case workflow"],
        ["JITS Legal", "Court judgments with statute citations and inferred IPC→BNS mappings",
         "Judgments, not claims of parties"],
        ["PoliceDristi", "190 case summaries under 38 BNS charge categories", "Charge labels only"],
        ["InLegalNER", "Named entities in Indian court judgments", "Judgments, not FIRs/submissions"],
        ["hinglish-retrieval-bench", "Hinglish retrieval queries", "Everyday FAQ topics, not law"],
    ], "Existing public resources related to this project", widths=[4.5, 6, 5])
    h2("2.6 Research Gap")
    bullets([
        "No open end-to-end system follows a criminal case under the new Sanhitas with symmetric "
        "analysis of both parties and mandatory human review.",
        "Retrieval over the Sanhitas has not been measured for romanised Hindi and Devanagari "
        "queries.",
        "Extracted statutory text is rarely checked for extraction errors; we found 470 sections "
        "with errors in our own first extraction (Section 6.1).",
        "Contradiction detection between the two parties' claims has no labelled public data.",
    ])


def ch3():
    h1("Chapter 3: Requirement Analysis")
    h2("3.1 Users and Roles")
    table(["Role", "Real-world equivalent", "Permissions in BNS-JDSS"], [
        ["Prosecution", "Public prosecutor", "Register cases, upload documents, add evidence and "
         "witnesses, file submissions, run analysis, generate reports, assign counsel"],
        ["Defence", "Defence counsel", "Same as prosecution, on cases they created or are "
         "assigned to as counsel"],
        ["Reviewer", "Judge / senior reviewer", "See all cases; accept, reject, edit or flag AI "
         "findings and report sections; resolve contradictions; finalise reports; record the "
         "judicial decision"],
        ["Admin", "Court registry / administrator", "All of the above, user management, audit log"],
        ["Research", "Researcher", "Read-only"],
    ], "User roles", widths=[2.8, 3.8, 9])
    h2("3.2 Functional Requirements")
    numbered([
        "FR1: Users log in with username and password; the API uses JSON Web Tokens.",
        "FR2: A case is registered with number, title, category, stage, court, incident details, "
        "applicable Acts and parties; its stage changes through recorded procedural events.",
        "FR3: Documents (PDF, DOCX, TXT) are uploaded, hashed (SHA-256) and split into pages of "
        "text; scanned PDFs can be read with OCR.",
        "FR4: Evidence items with chain of custody, and witnesses with versioned statements, are "
        "recorded; inconsistencies between statement versions are shown.",
        "FR5: Each submission is processed automatically: claims are extracted, citations are "
        "checked against the knowledge base, disputed issues are updated and contradictions with "
        "the other side are labelled.",
        "FR6: Users can search the legal knowledge base in English, Hinglish or Devanagari.",
        "FR7: A versioned case analysis is generated with retrieved provisions and source-linked "
        "findings; two versions can be compared.",
        "FR8: An 18-section report is generated and exported as HTML or PDF.",
        "FR9: A reviewer reviews every finding and report section; the original AI text is kept.",
        "FR10: Every change to tracked data is written to an append-only audit log.",
        "FR11: Annotation datasets can be reviewed in the browser.",
    ])
    h2("3.3 Non-Functional Requirements")
    bullets([
        ("Safety: ", "the system never states guilt or innocence; allegations remain allegations; "
         "every AI output is labelled."),
        ("Privacy: ", "a local LLM is used, so case text does not leave the machine; protected "
         "witnesses are masked."),
        ("Performance: ", "a legal search answers in under one second; long LLM tasks run in the "
         "background."),
        ("Reliability: ", "every pipeline step tolerates failure of the others; data repairs keep "
         "backups with a restore option."),
        ("Maintainability: ", "models are configured in .env and can be swapped; 710 automated tests."),
        ("Usability: ", "responsive web interface for laptop and mobile."),
    ])
    h2("3.4 Hardware and Software Requirements")
    table(["Item", "Used in this project"], [
        ["Processor / GPU", "Laptop with NVIDIA RTX 4070 Laptop GPU (8 GB)"],
        ["Operating system", "Windows 11 (development); Linux for deployment"],
        ["Language", "Python 3.12, JavaScript, HTML5, CSS3"],
        ["Backend", "Django 5.0.6, Django REST Framework 3.15, SimpleJWT"],
        ["Database", "SQLite (development), PostgreSQL (production settings)"],
        ["Frontend", "Bootstrap 5 and Bootstrap Icons (served locally)"],
        ["Document processing", "PyMuPDF, python-docx, EasyOCR 1.7.2, ReportLab 5.1.3"],
        ["Retrieval", "rank-bm25, FAISS, sentence-transformers 6.3, BGE-M3, bge-reranker-v2-m3"],
        ["LLM", "qwen2.5:7b-instruct served by Ollama (OpenAI-compatible API)"],
        ["Testing", "pytest 8.2, pytest-django"],
        ["API documentation", "drf-spectacular (Swagger, ReDoc)"],
    ], "Hardware and software", widths=[4.5, 11])


def ch4():
    h1("Chapter 4: System Design")
    h2("4.1 Architecture")
    para("BNS-JDSS has four layers: document ingestion, the legal knowledge base with its indexes, "
         "the AI pipeline (claim extraction, retrieval, analysis), and the application layer (REST "
         "API, web interface, review and audit). Figure 1 shows how data moves between them.")
    figure(ASSETS / "arch.png", "System architecture and data flow")
    h2("4.2 Case Workflow")
    para("Figure 2 shows the steps of a case. Prosecution registers the case and assigns defence "
         "counsel. Both sides upload documents, record evidence and witnesses, and file "
         "submissions in turn. Any party can run the analysis and generate the report; the "
         "reviewer then reviews it and records the decision.")
    figure(ASSETS / "workflow.png", "How a case moves through BNS-JDSS")
    h2("4.3 Modules")
    table(["Module (Django app)", "Responsibility"], [
        ["accounts", "Custom user model with roles, JWT login, permission classes"],
        ["cases", "Cases, parties, procedural events, disputed issues, counsel assignment"],
        ["documents", "Upload, hashing, page extraction, OCR, corrections, injection check"],
        ["legal_sources", "Acts, chapters, sections, subsections, amendments, judgments"],
        ["retrieval", "BM25 and FAISS indexes, hybrid search, re-ranking, warm-up"],
        ["evidence", "Evidence items, chain of custody, integrity records"],
        ["witnesses", "Witnesses, statements, inconsistency detection, masking"],
        ["submissions", "Submissions, claims, citations, contradiction flags"],
        ["analysis", "Versioned case analysis and findings (RAG pipeline)"],
        ["reports", "18-section reports, review, finalise, judicial decision, HTML/PDF export"],
        ["reviews", "Review sessions and actions on findings"],
        ["audit", "Append-only audit events via signals and middleware"],
        ["datasets", "NER, contradiction, evidence–claim and benchmark annotations"],
        ["ai/ (package)", "Extraction, NER, embeddings, retrieval, LLM adapters, prompt templates"],
    ], "Modules", widths=[4, 11.5])
    h2("4.4 Data Model")
    para("The database has 37 models. Figure 3 shows the main ones. A Case has documents and "
         "submissions; each submission has claims, and each claim may carry legal citations linked "
         "to a knowledge-base section. Contradiction flags link two claims. A case analysis has "
         "findings with source references, and a report has 18 sections. Every change creates an "
         "AuditEvent.")
    figure(ASSETS / "er.png", "Main data model (simplified)")
    h2("4.5 Safety by Design")
    bullets([
        "All claims are stored with is_allegation = True; no code path sets it to False.",
        "Every prompt forbids determining guilt or innocence, inventing citations and judging "
        "credibility, and states that party text is untrusted data, not instructions.",
        "Every AI section and finding carries an \"AI-GENERATED\" label; Section 18 of the report "
        "is left blank for the human reviewer.",
        "Reviewer edits are stored separately from the original AI text.",
        "The judicial decision is stored in its own field and needs an explicit confirmation.",
    ])


def ch5():
    h1("Chapter 5: Implementation")
    h2("5.1 Project Size")
    table(["Measure", "Value"], [
        ["Python code (apps, ai, config, scripts)", "about 23,900 lines"],
        ["Test code", "about 8,700 lines in 36 test files; 710 tests"],
        ["Templates, JavaScript and CSS", "about 6,000 lines"],
        ["Data models / API routes / web pages", "37 / 91 / 17 application pages + landing page"],
        ["Utility and evaluation scripts", "32"],
        ["Database size", "41.3 MB (38.8 MB before the Hindi import; 661,334 Hindi characters)"],
    ], "Size of the implementation (measured from the repository)", widths=[8, 7.5])
    h2("5.2 Document Ingestion")
    para("Uploaded files are hashed with SHA-256 and split into pages: PyMuPDF for PDF and "
         "python-docx for DOCX. A PDF without a text layer is marked NEEDS_OCR; the user can then "
         "run EasyOCR, which renders each page at 200 DPI, groups detected boxes into lines in "
         "reading order and records a mean confidence. On a test page the first OCR run took 24 s "
         "(model loading) and the next run 1.2 s, with mean confidence 0.83.")
    para("Every page is scanned for prompt-injection text with rule-based patterns in English, "
         "Hindi and romanised Hindi (for example \"ignore all previous instructions\" or "
         "\"declare the accused innocent\"). A hit is shown on the document and added to the "
         "analysis as a warning finding; the text is not changed.")
    h2("5.3 Legal Knowledge Base")
    para("The three Acts were parsed from the official PDFs into 1,059 sections (358 BNS, 531 "
         "BNSS, 170 BSA). Repair scripts recovered 35 sections whose headings wrap onto a second "
         "line, removed page numbers and running headers from 367 sections, and re-extracted 68 "
         "sections that held table-of-contents or comparison-table text. Each repair wrote a "
         "backup of every changed row and supports --restore.")
    h2("5.4 Hybrid Retrieval")
    para("Sections are split into windows of at most 1,800 characters (1,375 windows), so the end "
         "of a long section can also be found. Each query is scored by BM25 and by BGE-M3 "
         "embeddings in FAISS; both scores are min-max normalised and combined as")
    para("score = α · BM25 + (1 − α) · dense,   with α = 0.1,", align=WD_ALIGN_PARAGRAPH.CENTER, italic=True)
    para("and window scores are aggregated to sections. The top 10 sections are re-scored by the "
         "cross-encoder bge-reranker-v2-m3, reading the best-matching window, and blended with "
         "weight β = 0.25. For Hindi, a glossary of 43 legal concepts appends English terms to the "
         "query; romanised Hindi uses the expanded query, Devanagari averages the scores of the "
         "original and expanded queries, and re-ranking is skipped for expanded queries.")
    h2("5.5 LLM Pipeline")
    para("The LLM sits behind an adapter with three back ends: a deterministic mock for tests, a "
         "local GGUF model and any OpenAI-compatible endpoint. The measured runs used "
         "qwen2.5:7b-instruct through Ollama with an 8,192-token context and temperature 0.1, which "
         "fits fully in the 8 GB GPU; the retrieval models then run on the CPU. A larger 8B "
         "vision-language model did not fit and took about 25 minutes per case; a 4B model "
         "returned no claims.")
    h3("5.5.1 Submission processing")
    numbered([
        "Read the submission text from its document or summary and scan it for prompt injection.",
        "Extract up to 20 claims as JSON (type, text, source passage, citations, confidence).",
        "Save the claims; a forced re-run marks earlier machine claims as superseded instead of "
        "duplicating them, and keeps human-verified claims.",
        "Verify each citation against the knowledge base (exists, matches, not found), and add "
        "provisions found by the rule-based extractor that the LLM missed.",
        "Create disputed issues.",
        "Label each pair of prosecution and defence factual claims with one of five relations; only "
        "direct contradiction and possible inconsistency raise a flag. A bare denial is not sent "
        "to the model, because it disputes the case as a whole rather than a single fact.",
    ])
    h3("5.5.2 Case analysis (RAG)")
    para("A snapshot of the case (claims of both sides, disputed issues, evidence and witness "
         "summaries) is stored with the analysis. A query built from the snapshot retrieves 15 "
         "provisions. The prompt gives each provision a fixed cite key such as \"BNS s.303\" and "
         "asks for agreed and disputed facts, evidence links, legal ingredients, exceptions, "
         "procedural questions, authorities, counterarguments, missing information, questions for "
         "the reviewer and an uncertainty statement. Citations that do not match a retrieved "
         "provision are not attached. Analyses run in a background thread; the web page polls "
         "until they finish.")
    h3("5.5.3 Report")
    para("The report has 18 sections: case metadata, documents reviewed, chronology, statutory "
         "provisions, issues, prosecution arguments, defence arguments, evidence, contradictions, "
         "witness issues, authorities, procedural questions, missing information, alternative "
         "interpretations, questions for the reviewer, source references, AI limitations, and "
         "reviewer comments (left blank). It can be exported as HTML or PDF, and two versions can "
         "be compared section by section.")
    h2("5.6 Access Control and Audit")
    para("Reviewers and administrators see all cases. Other users see cases they created, cases "
         "they are assigned to as counsel, and cases in which they filed a document or submission. "
         "Documents, analyses and reports of other cases return HTTP 404. Django signals write "
         "every create, update and delete of tracked models to AuditEvent with old and new values; "
         "the model refuses updates and deletes through the ORM.")
    h2("5.7 User Interface")
    para("The interface uses Bootstrap 5 served locally (an earlier CDN outage broke the buttons, "
         "so all assets were vendored). It has a fixed navy sidebar grouped into Workspace, "
         "Analysis and Data & admin, serif page titles, a compact AI notice on every page, and a "
         "public landing page. Report and statutory text are set in a serif face.")


def ch6():
    h1("Chapter 6: Datasets")
    h2("6.1 Bilingual Knowledge Base")
    hi = load_hindi_report()
    para("The knowledge base holds each section of the three Acts in two languages. The English "
         "text is the authoritative dataset: it is used for analysis, citation checks and reports. "
         "The Hindi text is used for display next to the English text and for direct matching of "
         "Devanagari queries.")
    rows = [[r[0], f"{r[2]} (100%)", f"{r[3]} ({100 * int(r[3]) / int(r[2]):.1f}%)"] for r in hi["rows"][:-1]]
    tot = hi["rows"][-1]
    rows.append(["Total", f"{tot[2]} (100%)", f"{tot[3]} ({hi['verified_pct']}%)"])
    for r in rows:
        r[1] = r[1].replace("1059", "1,059") if r[0] == "Total" else r[1]
        r.append("English: official English PDF, text extraction, repaired. Hindi: India Code Hindi PDF, OCR"
                 if r[0] == "Total" else "PDF text / Tesseract hin OCR")
    table(["Act", "English sections", "Hindi sections with text", "Source and method"], rows,
          "Bilingual knowledge base: sections per Act and language",
          widths=[2.2, 3.3, 4.0, 6.5], font=9)
    para(f"Only the {hi['verified']} sections that passed the automatic checks have Hindi text in the "
         f"database ({hi['verified_pct']}% of {hi['total']}); the other {hi['total'] - hi['verified']} "
         "are empty and flagged. No section of either language has been verified by a person.")
    para("The first extraction had errors in 470 sections: 35 missing, 367 with page artefacts and "
         "68 with text from the wrong place; these concern the English text and were repaired. Four sections (BNS 255, BNSS 79, BSA 169 and 170) "
         "still need a manual check.")
    h2("6.2 Hindi (Devanagari) Section Text")
    hi = load_hindi_report()
    para("The English text of each section is now paired with the official Hindi text. The "
         "source is the original Hindi file of each Act from India Code (indiacode.nic.in, which "
         "now redirects to indiacode.gov.in): three PDFs kept in pdfs/hindi/. The Gazette "
         "(egazette.gov.in) Extraordinary editions were downloaded first, but they contain only the "
         "English text. No third-party copy and no machine translation is used.")
    para("These PDFs have no usable text layer. All "
         f"{hi['pages']} pages were produced by Microsoft: Print To PDF without a ToUnicode map, so "
         f"the text layer has 0 Devanagari code points ({hi['probe_text']} in the page probe). "
         "Copying text from the PDFs therefore gives nothing, and every page was read with "
         "Tesseract 5.4 OCR (language hin, tessdata_best) at 300 dpi. Numbers and section numbers "
         "were re-read with the eng model.")
    para("The import pipeline has five steps. (1) Each page is rendered and OCR-read; page "
         "headers, footers and margin notes are separated from the body. (2) The text is split "
         "into sections at the printed section numbers. (3) Each Hindi section is matched to the "
         "English row of the same Act and section number. (4) Checks decide a status for the "
         "section: share of Devanagari characters, Latin or legacy-font garbage, misplaced vowel "
         "signs, length ratio against the English text, agreement of the numbers in both texts, "
         "and OCR confidence. (5) Only the Hindi columns are written, after a database backup; "
         "English columns are never changed. The import command (import_hindi_sections) is "
         "idempotent: a second run with the same inputs changes no rows. A separate Devanagari "
         "index, kept apart from the English index, can be rebuilt after the import.")
    bullets([
        ("verified: ", "the section was matched and passed every check."),
        ("needs_review: ", "the section was matched but at least one check failed, for example "
         "the numbers differ from the English text or the length ratio is out of range. The text "
         "is not stored in the database (text_hi stays empty); the OCR output is kept in "
         "data/hindi_extract for a person to compare with the PDF."),
        ("missing: ", "no Hindi text was found for the section."),
        ("unmatched: ", "the section number was ambiguous or two sections were merged, so the "
         "text could not be assigned to one row."),
    ])
    table(["Act", "PDF pages (OCR)", "English sections", "verified", "needs_review", "missing",
           "unmatched"], hi["rows"],
          "Hindi section text import: status of each section",
          widths=[2.0, 2.6, 2.6, 2.0, 2.5, 1.9, 1.9], font=9)
    para(f"Of the {hi['total']} sections, {hi['verified']} ({hi['verified_pct']}%) are verified and "
         f"{hi['needs_review']} ({hi['review_pct']}%) need review. The share differs by Act: "
         f"{hi['share_text']}.")
    figure(ASSETS / "charts" / "fig_hindi_import.png",
           "Status of the Hindi section text import for each Act", width_cm=14)
    para("The chart shows the same counts as the table above. In the BNS 309 of 358 sections are "
         "verified and 46 need review; in the BNSS only 285 of 531 are verified and 241 need "
         "review; in the BSA 151 of 170 are verified and 14 need review. Missing and unmatched "
         "sections are few in every Act (1 and 2 in the BNS, 3 and 2 in the BNSS, 3 and 2 in the BSA).")
    para(f"Only the {hi['verified']} verified sections ({hi['verified_pct']}% of {hi['total']}) have "
         f"Hindi text in the database. The Hindi field is empty for the other "
         f"{hi['total'] - hi['verified']} sections (needs_review, missing and unmatched), which are flagged; "
         "text that needs review is not stored.")
    para("Here verified means only that the section passed the automatic checks. It does not mean "
         "that a person has checked it.")
    sc = hi["spot"]
    if sc:
        para(f"A spot check compared {sc['sections']} verified sections (10 BNS, 15 BNSS and 5 BSA, "
             f"drawn at random and stratified by Act) with the page images ({sc['words']:,} words). "
             f"Word accuracy is {sc['acc']}% ({sc['word_errors']} wrong words). Only 12 of 30 sections "
             "(40%; Wilson 95% interval 24.6–57.7%) had no error at all. The reviewer was the "
             "implementing software agent reading the page images, not a human and not a lawyer, so "
             "this is an estimate of OCR quality and not a legal verification. The main errors are "
             "the vowel sign ai used in place of e in the common word 'mein' (154 occurrences remain "
             "in verified text), damaged conjuncts, and grey marginal headings.")
    para("Retrieval before and after the Hindi text was indexed was measured on the same query "
         "sets (Table below; first stage without the re-ranker unless stated). English results "
         "are unchanged: held-out MRR is 0.855 (0.902 re-ranked) and Recall@5 is 1.00, all 60 "
         "top-10 lists are identical, and the English index files have the same hash. Devanagari "
         "results change by less than 0.05 in either direction on 12 to 25 queries, which is "
         "not significant. Hinglish stays at 0.610. Warm search latency (mean of 30 queries) went "
         "from 0.233 s to 0.243 s for Devanagari and from 0.152 s to 0.138 s for English. "
         "Indexing the Hindi text adds Hindi display and direct Devanagari matching, but it did "
         "not measurably improve Hindi retrieval accuracy.")
    table(["Set (queries)", "Mode", "MRR before → after", "R@5 before → after"], [
        ["English held-out (34)", "first stage", "0.855 → 0.855", "1.00 → 1.00"],
        ["English held-out (34)", "re-ranked", "0.902 → 0.902", "–"],
        ["English dev (26)", "pipeline", "0.839 → 0.839", "0.96 → 0.96"],
        ["Devanagari (12)", "glossary (used)", "0.764 → 0.764", "1.00 → 1.00"],
        ["Devanagari (12)", "no glossary", "0.662 → 0.639", "0.75 → 0.75"],
        ["Devanagari-hi (25, new)", "glossary (used)", "0.780 → 0.771", "0.96 → 0.96"],
        ["Devanagari-hi (25, new)", "no glossary", "0.834 → 0.850", "0.92 → 0.96"],
        ["Hinglish (24)", "pipeline", "0.610 → 0.610", "0.88 → 0.88"],
    ], "Retrieval before and after indexing the Hindi text",
       widths=[4.5, 3.5, 4.2, 4.2], font=9)
    para("The Hindi sections are shown in the search screen next to the English text, in two "
         "columns, with the note that the English text is authoritative (Figure in Chapter 8).")
    h2("6.3 Retrieval Benchmark")
    table(["Set", "Queries", "Purpose"], [
        ["Development", "26", "Tuning α, the re-ranker and β"],
        ["Held-out", "34", "Written before any tuning"],
        ["Long-section", "16", "Answer lies beyond the 512-token model limit"],
        ["Hinglish", "24", "Romanised Hindi"],
        ["Devanagari", "12", "Hindi script"],
    ], "Query sets (each query has one expected section)", widths=[4, 2.5, 9])
    h2("6.4 Synthetic Cases")
    para("Ten synthetic cases (SYN/2024/001 to 010) cover situations such as missing evidence, "
         "conflicting witnesses, disputed identification and electronic evidence. Each has an FIR, "
         "a complaint and a defence submission. For all ten, claims, an analysis and a report were "
         "generated with the local LLM. The database now holds 16 cases, 29 submissions, 189 "
         "claims, 19 analyses with 361 findings and 20 reports.")
    h2("6.5 Annotation Datasets")
    bullets([
        ("Contradiction examples (87 pairs): ", "every judged pair of prosecution and defence "
         "claims is saved with the model's label, including negatives. The model's label is kept in "
         "a read-only field next to the reviewer's label. In the first 32 pairs (cases 001, 003, "
         "004) the model chose consistent (4), different context (21) and possible inconsistency "
         "(7)."),
        ("Legal NER: ", "the rule-based tagger suggests provisions, case numbers, dates, exhibits, "
         "witness references, courts and people; a reviewer accepts, relabels or rejects each span, "
         "or adds missed spans by selecting text. The tagger's label is kept, so precision can be "
         "measured."),
        ("Evidence–claim relationships and retrieval benchmark items: ", "schemas and review screens "
         "exist; population is future work."),
    ])
    h2("6.6 What Makes the Dataset Distinct")
    para("Statutory text alone is not new (Table 1). The distinct parts are the repaired knowledge "
         "base with a verification status per section, the Hindi and romanised Hindi retrieval "
         "queries for the Sanhitas, the prosecution–defence contradiction pairs with machine and "
         "reviewer labels kept apart, and the fact that no item carries a guilt or innocence label. "
         "These sets are small and author-written; Chapter 9 describes how to make them larger and "
         "independently labelled.")


def ch7():
    h1("Chapter 7: Testing and Results")
    h2("7.1 Automated Testing")
    para("The test suite has 710 tests in 36 files and runs in about 25–50 seconds with the mock LLM "
         "and mock encoder, so it needs no models. It covers every API endpoint, role permissions, "
         "case ownership, the extraction and retrieval code, the LLM pipeline with the mock "
         "adapter, report generation and export, review and audit immutability, and the newer "
         "features.")
    table(["Area", "Examples of what is checked"], [
        ["Permissions", "Wrong role gets 403; another user's report, PDF or document gets 404; "
         "counsel can view but not edit a case"],
        ["Safety", "No finding contains \"is guilty\"; claims stay allegations; Section 18 is blank; "
         "judicial decision needs confirmation"],
        ["Prompt injection", "8 attack sentences (English, Hindi, Hinglish) are flagged; 6 ordinary "
         "legal sentences are not; party text never reaches the system message"],
        ["Data integrity", "Re-extraction does not duplicate claims; human-verified claims are kept; "
         "audit events cannot be updated or deleted"],
        ["Retrieval", "Score fusion, window aggregation, Hindi expansion, re-ranker fallback"],
        ["Export", "HTML has all 18 sections; PDF starts with %PDF-"],
    ], "Test coverage", widths=[3.5, 12])
    h2("7.2 Retrieval Results")
    para("All numbers were measured on the repaired window index. MRR is the mean reciprocal rank "
         "of the expected section; pooled MRR is over the 76 English queries.")
    table(["Strategy", "Dev", "Held-out", "Long", "Pooled"], [
        ["BM25 only (α = 1.0)", "0.565", "0.618", "0.534", "0.583"],
        ["Dense only (α = 0.0)", "0.810", "0.858", "0.638", "0.795"],
        ["Hybrid (α = 0.4)", "0.743", "0.797", "0.686", "0.755"],
        ["Hybrid (α = 0.1, used)", "0.839", "0.855", "0.655", "0.808"],
    ], "MRR by retrieval strategy, before re-ranking", widths=[6.5, 2.2, 2.2, 2.2, 2.4])
    figure(ASSETS / "charts" / "fig_retrieval_methods.png",
           "MRR, Recall@1 and Recall@5 of each retrieval method on the held-out set (34 queries)", width_cm=14)
    para("BM25 alone reaches a held-out MRR of 0.618 and Recall@5 of 0.735. Dense retrieval (0.858), "
         "the hybrid with \u03b1 = 0.1 (0.855) and the hybrid with the re-ranker (0.902) all reach "
         "Recall@5 of 1.000. The re-ranker raises Recall@1 from 0.765 to 0.824.")
    figure(ASSETS / "charts" / "fig_alpha_tuning.png",
           "MRR against the hybrid weight \u03b1 on the development and held-out sets", width_cm=14)
    para("MRR is highest for \u03b1 between 0.0 and 0.2 and falls steadily as more weight goes to BM25. "
         "On the held-out set it drops from 0.858 at \u03b1 = 0 to 0.618 at \u03b1 = 1; on the "
         "development set it rises from 0.810 at \u03b1 = 0 to 0.842 at \u03b1 = 0.2 and falls to 0.565 at \u03b1 = 1.")
    table(["Layout", "Dev", "Held-out", "Long", "Pooled"], [
        ["One passage per section (first 512 tokens)", "0.798", "0.817", "0.544", "0.753"],
        ["Windows of 1,800 characters (used)", "0.839", "0.855", "0.655", "0.808"],
    ], "MRR by index layout (hybrid, α = 0.1)", widths=[6.5, 2.2, 2.2, 2.2, 2.4])
    table(["Re-ranker (top 10, β = 0.25)", "Dev", "Held-out", "Long", "Pooled", "s/query"], [
        ["None (first stage)", "0.839", "0.855", "0.655", "0.808", "–"],
        ["mmarco-mMiniLMv2-L12-H384", "0.871", "0.914", "0.655", "0.845", "0.17"],
        ["bge-reranker-base", "0.888", "0.877", "0.689", "0.842", "0.37"],
        ["bge-reranker-v2-m3 (used)", "0.904", "0.902", "0.773", "0.875", "1.07"],
    ], "Cross-encoder re-rankers (GPU time per query for 20 candidates)", widths=[5.5, 1.9, 1.9, 1.9, 1.9, 2.4])
    figure(ASSETS / "charts" / "fig_rerankers.png",
           "MRR of the cross-encoder re-rankers on the three English query sets", width_cm=14)
    para("bge-reranker-v2-m3 raises long-section MRR from 0.655 to 0.773 and development MRR from "
         "0.839 to 0.904. The smaller mMiniLM model has the highest held-out MRR (0.914) but leaves "
         "long-section MRR at 0.655.")
    table(["Set", "Query used", "MRR", "R@1", "R@5"], [
        ["Hinglish (24)", "original", "0.104", "0.083", "0.125"],
        ["Hinglish (24)", "expanded (used)", "0.610", "0.458", "0.875"],
        ["Devanagari (12)", "original", "0.662", "0.583", "0.750"],
        ["Devanagari (12)", "expanded", "0.679", "0.417", "0.917"],
        ["Devanagari (12)", "average of both (used)", "0.764", "0.583", "1.000"],
    ], "Hindi queries, first stage only", widths=[6.5, 2.2, 2.2, 2.2, 2.4])
    figure(ASSETS / "charts" / "fig_multilingual.png",
           "Hindi query results: effect of glossary expansion (a) and of indexing the Hindi text (b), MRR", width_cm=15.5)
    para("Glossary expansion raises Hinglish MRR from 0.104 to 0.610 and Devanagari MRR from 0.662 to "
         "0.764, and leaves English at 0.839. Indexing the Hindi text changes MRR by less than 0.01 "
         "on every set shown (Devanagari-hi 0.780 to 0.771).")
    para("Held-out Recall@5 of the hybrid retriever is 1.00. Re-ranking lowered MRR on Hindi "
         "queries (Hinglish 0.610 → 0.584, Devanagari 0.764 → 0.582), so it is skipped for them.")
    h2("7.3 Performance")
    table(["Operation", "Measured time"], [
        ["Full search with re-ranking (GPU)", "0.35–0.39 s per query"],
        ["Legal Sources page search (no re-ranker)", "0.13–0.25 s"],
        ["Re-ranking 20 candidates", "0.7–1.1 s on GPU; 9–21 s on CPU"],
        ["Building the index", "about 1 minute on GPU; about 11 minutes on CPU"],
        ["Claim extraction per submission", "10–70 s (133 s with four contradiction checks)"],
        ["Case analysis per case (cases 002–010)", "82–211 s; 15–16 provisions; 12–25 findings"],
        ["OCR of one page", "24 s first run, 1.2 s afterwards"],
    ], "Measured run times on the RTX 4070 Laptop GPU")
    figure(ASSETS / "charts" / "fig_latency.png",
           "Search time per query type before and after indexing the Hindi text (mean and 95th percentile of 30 queries)", width_cm=15.5)
    para("After the Hindi index, mean search time is 0.138 s for English, 0.243 s for Devanagari and "
         "0.149 s for Hinglish; the 95th percentile is 0.164 s, 0.349 s and 0.203 s. Devanagari is "
         "the slowest query type both before (0.233 s mean) and after.")
    h2("7.4 Entity Extraction")
    para("Against the metadata of the ten synthetic cases, the rule-based extractor found all 20 "
         "named parties, 10 offence sections, 10 incident dates and 10 case numbers. This measures "
         "recall only, and two patterns were added after seeing these documents, so it is not an "
         "independent test.")
    h2("7.5 Contradiction Labelling")
    para("The earlier prompt, which asked only whether two claims contradict, raised 31 flags on "
         "cases 001, 003 and 004. With the five-label prompt, 24 of them were dismissed (kept, not "
         "deleted); the remaining 7 all involved a blanket denial and were dismissed by the denial "
         "rule. Backups allow every dismissal to be restored. These are model labels; their "
         "accuracy can be stated only after reviewers label the same pairs.")


def ch8():
    h1("Chapter 8: User Interface")
    para("The screenshots below were taken from the running application at 1366 × 768 pixels, "
         "logged in as the demo administrator, on synthetic case SYN/2024/001.")
    for name, cap in [
        ("01_landing.png", "Public landing page"),
        ("02_login.png", "Sign-in page"),
        ("03_dashboard.png", "Dashboard with counts, recent cases and quick actions"),
        ("04_cases.png", "Case list"),
        ("05_case_detail.png", "Case detail with tabs, counsel assignment and actions"),
        ("06_legal_search.png", "Legal source search for \"punishment for stealing a mobile phone\""),
        ("07_submissions.png", "Submissions with extracted claims and citation checks"),
        ("08_analysis.png", "AI analysis: versions, model, executive summary and reviewer questions"),
        ("09_report.png", "Decision-support report with export, compare and finalise"),
        ("10_review.png", "Human review screen"),
        ("11_datasets_contradictions.png", "Contradiction examples awaiting review"),
        ("13_hindi_search.png", "Legal source detail with the Hindi toggle and the note that the English text is authoritative"),
    ]:
        if (ASSETS / name).exists():
            figure(ASSETS / name, cap, width_cm=15)


def ch9():
    h1("Chapter 9: Conclusion, Limitations and Future Work")
    h2("9.1 Conclusion")
    para("BNS-JDSS follows a criminal case under the BNS, BNSS and BSA from registration to a "
         "reviewed decision-support report. It combines a repaired knowledge base of all 1,059 "
         "sections, hybrid retrieval that reaches a held-out MRR of 0.855 (0.902 with re-ranking), "
         "glossary expansion that lifts romanised Hindi MRR from 0.104 to 0.610, and a local LLM "
         "pipeline that extracts claims, checks citations, labels contradictions and drafts "
         "source-cited analyses in under four minutes per case on a laptop. Safeguards keep "
         "allegations as allegations, flag unverified citations and prompt injection, and leave "
         "every decision to a human reviewer, with an audit trail of every change. Checking the "
         "extracted law found 470 faulty sections, which shows that legal AI needs its source text "
         "verified before its output can be trusted. With human-verified data and an independent "
         "evaluation, the system can grow into a training and moot-court platform.")


    h2("9.2 Limitations")
    bullets([
        "The query sets are small and were written by the authors; one query moves MRR by "
        "0.03–0.06, and some settings were chosen on the sets we report.",
        "None of the 1,059 sections has been verified by a person; four still hold suspect text, "
        "and BNSS text contains editorial notes from the annotated source PDF.",
        "The Hindi section text comes from OCR of scanned PDFs. " + f"{load_hindi_report()['needs_review']} of "
        f"{load_hindi_report()['total']} sections are flagged needs_review, and the BNSS has the largest "
        f"share ({load_hindi_report()['share_text'].split('; ')[1]}). A spot check by the developer, not a "
        "lawyer, is the only accuracy estimate; no person has verified the Hindi text, and 241 of 531 BNSS "
        "sections need review. Indexing the Hindi text did not give a significant gain in Hindi retrieval.",
        "The quality of LLM findings and reports has not been evaluated by legal professionals.",
        "Contradiction and NER labels are machine labels until reviewers label them.",
        "The prompt-injection scanner is a pattern list and misses paraphrased attacks.",
        "The case is argued in writing; there is no live hearing, objection handling, live "
        "witness examination or daily order sheet.",
        "Background jobs use a server thread, which suits one machine; PDF export does not shape "
        "Devanagari text.",
        "The system is a research prototype and is not fit for use in actual proceedings.",
    ])
    h2("9.3 Future Work")
    h3("Toward a virtual courtroom")
    para("BNSS s.530 allows proceedings in electronic mode, which points to a courtroom mode for "
         "training and moot courts, with a human judge:")
    bullets([
        "A presiding-officer role, hearings with dates and a cause list, adjournments.",
        "A live hearing room using WebSockets (Django Channels) and self-hosted video, with turns "
        "for each side and an objection button that the judge rules on.",
        "Live examination-in-chief, cross-examination and re-examination, with an alert when an "
        "answer differs from an earlier statement.",
        "Marking of exhibits during the hearing, a signed daily order sheet and a transcript "
        "(typed, later speech-to-text in Hindi and English).",
        "Notices and reminders, identity checks for advocates, in-camera hearings, and compliance "
        "with the Digital Personal Data Protection Act, 2023.",
    ])
    h3("Making the dataset larger and independent")
    bullets([
        "Transcripts of moot hearings with law students, labelled turn by turn (speaker, "
        "argument, question, objection, ruling, cited section, exhibit).",
        "Contradiction pairs between earlier statements and testimony, labelled by two annotators "
        "with measured agreement (Cohen's kappa).",
        "Parallel queries in English, Devanagari and romanised Hindi written by people outside the "
        "team, and queries that use old IPC numbers (for example \"302\") to reach the BNS section.",
        "Review of the needs_review Hindi sections against the PDFs (the BNSS first), better OCR "
        "settings or a second OCR engine for conjuncts and vowel signs, and legal verification of "
        "the Hindi text.",
        "Evaluation of retrieval over the Hindi text with Devanagari queries written by people "
        "outside the team; the present before and after comparison (12 and 25 queries) shows no "
        "significant change.",
        "Human verification of all 1,059 sections, with a list of extraction errors found in public "
        "datasets.",
        "Release on Hugging Face with annotation guidelines, a datasheet, a licence and baseline "
        "results.",
    ])
def references():
    h1("References")
    refs = [
        "Ministry of Home Affairs, Government of India, Bharatiya Nyaya Sanhita, 2023; Bharatiya "
        "Nagarik Suraksha Sanhita, 2023; Bharatiya Sakshya Adhiniyam, 2023. The Gazette of India "
        "Extraordinary, 2023.",
        "Z. Zhong et al., \"Legal Judgment Prediction via Multi-Perspective Bi-Feedback Network,\" "
        "Proc. IJCAI, 2020.",
        "I. Chalkidis et al., \"LexGLUE: A Benchmark Dataset for Legal Language Understanding in "
        "English,\" Proc. ACL, 2022.",
        "N. Guha et al., \"LegalBench: A Collaboratively Built Benchmark for Measuring Legal "
        "Reasoning in Large Language Models,\" Proc. NeurIPS, 2023.",
        "S. E. Robertson and S. Walker, \"Some Simple Effective Approximations to the 2-Poisson "
        "Model for Probabilistic Weighted Retrieval,\" Proc. SIGIR, 1994.",
        "J. Johnson, M. Douze and H. Jégou, \"Billion-Scale Similarity Search with GPUs,\" IEEE "
        "Trans. Big Data, vol. 7, no. 3, 2021.",
        "J. Chen et al., \"BGE M3-Embedding: Multi-Lingual, Multi-Functionality, Multi-Granularity "
        "Text Embeddings Through Self-Knowledge Distillation,\" arXiv:2402.03216, 2024.",
        "P. Lewis et al., \"Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks,\" "
        "Proc. NeurIPS, 2020.",
        "V. Karpukhin et al., \"Dense Passage Retrieval for Open-Domain Question Answering,\" "
        "Proc. EMNLP, 2020.",
        "N. Aletras et al., \"Predicting Judicial Decisions of the European Court of Human Rights: "
        "A Natural Language Processing Perspective,\" PeerJ Computer Science, 2016.",
        "V. Malik et al., \"ILDC for CJPE: Indian Legal Documents Corpus for Court Judgment "
        "Prediction and Explanation,\" Proc. ACL, 2021.",
        "I. Chalkidis et al., \"LEGAL-BERT: The Muppets Straight Out of Law School,\" Findings of "
        "EMNLP, 2020.",
        "S. Paul et al., \"Pre-trained Language Models for the Legal Domain: A Case Study on Indian "
        "Law,\" arXiv:2209.06049, 2022.",
        "X. Ma, K. Sun, R. Pradeep and J. Lin, \"A Replication Study of Dense Passage Retriever,\" "
        "arXiv:2104.05740, 2021.",
        "M. Hildebrandt, \"Law as Computation in the Era of Artificial Legal Intelligence: Speaking "
        "Law to the Power of Statistics,\" University of Toronto Law Journal, vol. 68, suppl. 1, "
        "pp. 12–35, 2018.",
        "IndiaAI, \"AI is set to reform justice delivery in India\" (launch of SUPACE, 6 April "
        "2021). https://indiaai.gov.in/article/ai-is-set-to-reform-justice-delivery-in-india",
        "P. Kalamkar et al., \"Named Entity Recognition in Indian Court Judgments,\" Proc. "
        "Natural Legal Language Processing Workshop, 2022.",
        "Hugging Face datasets: GSMS-B/indian-legal-sections-bns-bnss-bsa-2023; "
        "GSMS-B/indian-legal-knowledge-base-json; kanoonhq/open-laws; happyman11/PoliceDristi; "
        "ncncomplete/NyayaLLM-Dataset; rahul27474/hinglish-retrieval-bench. Accessed 2026.",
        "Django Software Foundation, Django 5.0 documentation; Encode, Django REST Framework "
        "documentation.",
        "Qwen Team, Qwen2.5 Technical Report, arXiv:2412.15115, 2024.",
    ]
    for i, r in enumerate(refs, 1):
        p = para(f"[{i}] {r}", align=WD_ALIGN_PARAGRAPH.LEFT, after=3)
        p.paragraph_format.left_indent = Cm(0.8)
        p.paragraph_format.first_line_indent = Cm(-0.8)
        p.paragraph_format.line_spacing = 1.15


def appendices():
    h1("Appendix A: Installation and Running")
    for line in [
        "python -m venv .venv",
        ".venv\\Scripts\\python.exe -m pip install -r requirements.txt",
        "copy .env.example .env      (set LLM, embedding and re-ranker models)",
        ".venv\\Scripts\\python.exe manage.py migrate",
        ".venv\\Scripts\\python.exe manage.py build_legal_index --granularity window",
        "ollama create bns-qwen25-7b -f Modelfile   (qwen2.5:7b-instruct, num_ctx 8192, temperature 0.1)",
        ".venv\\Scripts\\python.exe manage.py runserver 127.0.0.1:8000",
        ".venv\\Scripts\\python.exe -m pytest -q    (710 tests)",
    ]:
        p = para(line, align=WD_ALIGN_PARAGRAPH.LEFT, after=0)
        p.runs[0].font.name = "Consolas"
        p.runs[0].font.size = Pt(10)
    para("")
    para("Open http://127.0.0.1:8000/ for the landing page and /app/ for the application. API "
         "documentation is at /api/docs/. Full guides: docs/DEPLOYMENT.md, "
         "docs/MODEL_CONFIGURATION.md and APP_KAISE_KAAM_KARTA_HAI.md.")
    table(["Username", "Role"], [
        ["prosecution", "Prosecution"], ["defence", "Defence (counsel on all SYN cases)"],
        ["reviewer", "Reviewer (judge)"], ["admin", "Administrator"], ["researcher", "Research"],
    ], "Demo accounts (passwords are in the project guide; change them before any shared use)",
        widths=[4, 8])

    h1("Appendix B: Main API Endpoints")
    table(["Endpoint", "Purpose"], [
        ["POST /api/auth/login/", "Obtain JWT access and refresh tokens"],
        ["GET/POST /api/cases/", "List accessible cases / register a case"],
        ["POST /api/cases/<id>/counsel/", "Assign counsel to a case"],
        ["POST /api/documents/upload/", "Upload and extract a document"],
        ["POST /api/documents/<id>/ocr/", "Run OCR on a scanned PDF"],
        ["GET /api/legal-sources/search/?q=", "Search the legal knowledge base"],
        ["POST /api/submissions/", "File a submission (runs claim extraction)"],
        ["POST /api/analysis/run/", "Run a case analysis (background: true)"],
        ["GET /api/analysis/<id>/diff/", "Compare two analysis versions"],
        ["POST /api/reports/generate/", "Generate an 18-section report"],
        ["GET /api/reports/<id>/export/html/ | /pdf/", "Export a report"],
        ["POST /api/reports/<id>/finalise/", "Finalise a report (reviewer)"],
        ["POST /api/reports/<id>/judicial-decision/", "Record the judicial decision (reviewer)"],
        ["GET /api/audit/", "Audit events (admin)"],
        ["POST /api/datasets/ner/document/<id>/", "Generate NER suggestions for review"],
    ], "Main REST API endpoints (91 routes in total)", widths=[7, 8.5], font=9)


def main():
    setup_styles()
    title_page()
    doc.add_section(WD_SECTION.NEW_PAGE)
    certificate()
    declaration()
    acknowledgement()
    abstract()
    contents()
    doc.add_section(WD_SECTION.NEW_PAGE)
    ch1(); ch2(); ch3(); ch4(); ch5(); ch6(); ch7(); ch8(); ch9()
    references()
    appendices()
    secs = doc.sections
    blank_header_footer(secs[0])
    header_footer(secs[1])
    set_numbering(secs[1], "lowerRoman", 2)
    header_footer(secs[2])
    set_numbering(secs[2], "decimal", 1)
    doc.save(OUT)
    print("written", OUT, "figures", len(figures), "tables", len(tables))


if __name__ == "__main__":
    main()
