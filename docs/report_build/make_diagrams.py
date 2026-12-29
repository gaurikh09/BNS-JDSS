"""Draw the architecture and workflow diagrams for the project report (PIL only)."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent.parent / "report_assets"
OUT.mkdir(parents=True, exist_ok=True)

NAVY = (20, 33, 61)
BRASS = (176, 141, 87)
PAPER = (246, 244, 239)
GREY = (225, 222, 214)
BLUE = (219, 231, 247)
WHITE = (255, 255, 255)


def font(size, bold=False):
    for name in (["arialbd.ttf", "segoeuib.ttf"] if bold else ["arial.ttf", "segoeui.ttf"]):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


F = font(20)
FB = font(22, True)
FT = font(30, True)


def box(d, xy, text, fill=WHITE, outline=NAVY, f=F):
    x0, y0, x1, y1 = xy
    d.rounded_rectangle(xy, radius=14, fill=fill, outline=outline, width=3)
    lines = text.split("\n")
    hs = [d.textbbox((0, 0), ln, font=f) for ln in lines]
    total = sum(b[3] - b[1] for b in hs) + 6 * (len(lines) - 1)
    y = (y0 + y1 - total) / 2
    for ln, b in zip(lines, hs):
        w = b[2] - b[0]
        d.text(((x0 + x1 - w) / 2, y), ln, fill=NAVY, font=f)
        y += (b[3] - b[1]) + 6


def arrow(d, pts, color=NAVY, dashed=False):
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if dashed:
            n = int(max(abs(x1 - x0), abs(y1 - y0)) // 14) or 1
            for i in range(0, n, 2):
                a = (x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n)
                b = (x0 + (x1 - x0) * min(i + 1, n) / n, y0 + (y1 - y0) * min(i + 1, n) / n)
                d.line([a, b], fill=color, width=3)
        else:
            d.line([(x0, y0), (x1, y1)], fill=color, width=3)
    (x0, y0), (x1, y1) = pts[-2], pts[-1]
    if x1 == x0:
        s = 1 if y1 > y0 else -1
        d.polygon([(x1, y1), (x1 - 9, y1 - 16 * s), (x1 + 9, y1 - 16 * s)], fill=color)
    else:
        s = 1 if x1 > x0 else -1
        d.polygon([(x1, y1), (x1 - 16 * s, y1 - 9), (x1 - 16 * s, y1 + 9)], fill=color)


def architecture():
    W, H = 1600, 1180
    im = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(im)
    d.text((40, 28), "BNS-JDSS: system architecture and data flow", fill=NAVY, font=FT)
    bw, bh = 360, 110
    cols = [80, 620, 1160]
    rows = [120, 300, 480, 660, 860]
    B = {}

    def put(key, c, r, text, fill=WHITE):
        x, y = cols[c], rows[r]
        B[key] = (x, y, x + bw, y + bh)
        box(d, B[key], text, fill=fill)

    put("up", 0, 0, "Uploads\n(PDF, DOCX, TXT)")
    put("ext", 0, 1, "Text extraction, OCR\nprompt-injection scan")
    put("sub", 0, 2, "Claim extraction (LLM)\n+ legal NER, citations")
    put("con", 0, 3, "Contradiction\nlabelling (LLM)")
    put("rev", 0, 4, "Human review\n(Reviewer / Judge)", fill=BLUE)
    put("kb", 1, 0, "BNS / BNSS / BSA\n1,059 sections", fill=GREY)
    put("idx", 1, 1, "BM25 + FAISS (BGE-M3)\n1,375 windows", fill=GREY)
    put("ret", 1, 2, "Hybrid retrieval\n+ cross-encoder re-ranker")
    put("ana", 1, 3, "Case analysis\n(local LLM, RAG)")
    put("rep", 1, 4, "18-section report\nHTML / PDF")
    put("api", 2, 0, "Django REST API\nJWT + role-based access")
    put("ui", 2, 1, "Web UI (Bootstrap)\n17 pages + landing page")
    put("aud", 2, 3, "Audit events\n(append-only)", fill=GREY)
    put("ds", 2, 4, "Datasets: NER,\ncontradictions, benchmark", fill=GREY)

    def mid_bottom(k): x0, y0, x1, y1 = B[k]; return ((x0 + x1) // 2, y1)
    def mid_top(k): x0, y0, x1, y1 = B[k]; return ((x0 + x1) // 2, y0)
    def mid_right(k): x0, y0, x1, y1 = B[k]; return (x1, (y0 + y1) // 2)
    def mid_left(k): x0, y0, x1, y1 = B[k]; return (x0, (y0 + y1) // 2)

    for a, b in [("up", "ext"), ("ext", "sub"), ("sub", "con"), ("con", "rev"),
                 ("kb", "idx"), ("idx", "ret"), ("ret", "ana"), ("ana", "rep"), ("api", "ui")]:
        arrow(d, [mid_bottom(a), mid_top(b)])
    arrow(d, [mid_right("sub"), mid_left("ret")])
    arrow(d, [mid_left("rep"), mid_right("rev")])
    arrow(d, [mid_right("rev")[0] - 0, mid_bottom("rev")[1]] and [mid_bottom("rev"), (mid_bottom("rev")[0], 1060),
               (mid_bottom("ds")[0], 1060), mid_bottom("ds")])
    arrow(d, [mid_right("ana"), mid_left("aud")], dashed=True)

    d.text((80, 1100), "Grey: stored data.  Blue: human step.  Dashed: changes written to the audit table.",
           fill=(80, 80, 80), font=F)
    im.save(OUT / "arch.png")


def workflow():
    steps = [
        ("1", "Register\ncase", "Prosecution"),
        ("2", "Assign\ncounsel", "Case creator"),
        ("3", "Upload\ndocuments", "Both sides"),
        ("4", "Evidence &\nwitnesses", "Both sides"),
        ("5", "File\nsubmissions", "Both sides"),
        ("6", "Run\nanalysis", "Any party"),
        ("7", "Generate\nreport", "Any party"),
        ("8", "Review &\nfinalise", "Reviewer"),
    ]
    W, H = 1760, 470
    im = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(im)
    d.text((40, 24), "How a case moves through BNS-JDSS", fill=NAVY, font=FT)
    bw, gap, y0 = 180, 30, 130
    for i, (n, t, who) in enumerate(steps):
        x = 40 + i * (bw + gap)
        d.rounded_rectangle((x, y0, x + bw, y0 + 190), radius=14, fill=WHITE, outline=NAVY, width=3)
        d.ellipse((x + 64, y0 - 26, x + 116, y0 + 26), fill=BRASS)
        nb = d.textbbox((0, 0), n, font=FB)
        d.text((x + 90 - (nb[2] - nb[0]) / 2, y0 - 15), n, fill=WHITE, font=FB)
        for j, ln in enumerate(t.split("\n")):
            lb = d.textbbox((0, 0), ln, font=FB)
            d.text((x + bw / 2 - (lb[2] - lb[0]) / 2, y0 + 50 + j * 30), ln, fill=NAVY, font=FB)
        wb = d.textbbox((0, 0), who, font=F)
        d.text((x + bw / 2 - (wb[2] - wb[0]) / 2, y0 + 145), who, fill=(110, 90, 50), font=F)
        if i < len(steps) - 1:
            arrow(d, [(x + bw + 2, y0 + 95), (x + bw + gap - 2, y0 + 95)])
    d.text((40, 380), "Every step is recorded in the audit log. The judicial decision is stored separately "
                      "from AI-generated content.", fill=(80, 80, 80), font=F)
    im.save(OUT / "workflow.png")


def er():
    W, H = 1600, 900
    im = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(im)
    d.text((40, 24), "Main data model (simplified)", fill=NAVY, font=FT)
    ents = {
        "User": (60, 110, "username, role (Admin, Pros.,\nDefence, Reviewer, Research)"),
        "Case": (620, 110, "case_number, stage, category,\ncreated_by, counsel (M2M)"),
        "CaseDocument": (1180, 110, "file, sha256, pages,\ninjection_check"),
        "Submission": (620, 340, "party, type, summary,\ndocument"),
        "Claim": (60, 340, "type, text, is_allegation,\nsuperseded_at"),
        "LegalCitation": (60, 570, "act, section, verification\nstatus -> Section"),
        "ContradictionFlag": (620, 570, "claim_a, claim_b,\nseverity, status"),
        "CaseAnalysis": (1180, 340, "version, model, snapshot,\nretrieval_sources"),
        "AnalysisFinding": (1180, 570, "type, content, source_refs,\nreview_status"),
        "Report (18 sections)": (620, 760, "version, status,\njudicial_decision"),
        "Section (KB)": (60, 760, "act, number, heading,\nstatutory_text"),
        "AuditEvent": (1180, 760, "table, object, action,\nchanges, actor"),
    }
    bw, bh = 360, 120
    for name, (x, y, attrs) in ents.items():
        d.rounded_rectangle((x, y, x + bw, y + bh), radius=10, fill=WHITE, outline=NAVY, width=3)
        d.rectangle((x + 2, y + 2, x + bw - 2, y + 38), fill=NAVY)
        d.text((x + 14, y + 8), name, fill=WHITE, font=FB)
        for j, ln in enumerate(attrs.split("\n")):
            d.text((x + 14, y + 50 + j * 28), ln, fill=NAVY, font=F)

    def c(name, side):
        x, y, _ = ents[name]
        return {"l": (x, y + bh // 2), "r": (x + bw, y + bh // 2),
                "t": (x + bw // 2, y), "b": (x + bw // 2, y + bh)}[side]

    for a, sa, b, sb in [("User", "r", "Case", "l"), ("Case", "r", "CaseDocument", "l"),
                         ("Case", "b", "Submission", "t"), ("Submission", "l", "Claim", "r"),
                         ("Claim", "b", "LegalCitation", "t"), ("Submission", "b", "ContradictionFlag", "t"),
                         ("Submission", "r", "CaseAnalysis", "l"), ("CaseAnalysis", "b", "AnalysisFinding", "t"),
                         ("LegalCitation", "b", "Section (KB)", "t"), ("ContradictionFlag", "b", "Report (18 sections)", "t")]:
        arrow(d, [c(a, sa), c(b, sb)])
    im.save(OUT / "er.png")


if __name__ == "__main__":
    architecture()
    workflow()
    er()
    print("diagrams written to", OUT)
