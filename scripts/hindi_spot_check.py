"""
scripts/hindi_spot_check.py
───────────────────────────
Draw the 30-section spot-check sample of verified Hindi sections and render
the matching PDF region for each, so the stored text can be compared with
the page image.

Sample: random.Random(SEED), stratified proportionally to act size
(BNS 10, BNSS 15, BSA 5 of 1,059). If an act has fewer verified rows than its
quota, the shortfall is drawn from the other acts and recorded.

Outputs (data/validation/):
    hindi_spot_check_sample.json     section ids, act, number, source
    hindi_spot_check/<act>_<num>.png the PDF region of the section (120 dpi)
    hindi_spot_check_sheet.md        stored title and text per section

Verdicts are recorded by the reviewer in hindi_spot_check_result.json:
{"<act>_<num>": {"pass": bool, "errors": [...], "words": n}}. With --score,
the script reads that file and prints the pass rate with a Wilson 95% interval.

Usage
-----
    python scripts/hindi_spot_check.py            # draw + render
    python scripts/hindi_spot_check.py --score    # summarise verdicts
"""
import argparse
import json
import math
import os
import random
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

OUT = PROJECT_ROOT / "data" / "validation"
# Seeds 20261209 and 20261210 drew earlier samples. Extraction fixes were made
# after reviewing 3 and then 7 of their sections (heading gap and दृष्टांत, then
# the glyph mappings in hindi_ocr.FIXES), so the reported sample uses this seed
# and was drawn after the last change.
# Seed 20261211 was a pilot (data/validation/hindi_spot_check_pilot.json) that
# found further systematic errors; they were fixed and this seed drawn after.
SEED = 20261212
QUOTA = {"BNS": 10, "BNSS": 15, "BSA": 5}
DPI = 120


def wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(c - h, 3), round(c + h, 3))


def draw():
    import django
    django.setup()
    import fitz
    from PIL import Image
    from apps.legal_sources import hindi_import as hi
    from apps.legal_sources.models import HindiStatus, Section
    from ai.extraction.hindi_sections import split_sections

    rng = random.Random(SEED)
    sample, shortfall = [], 0
    pools = {}
    for act in QUOTA:
        pools[act] = list(Section.objects.filter(act__code=act, hindi_status=HindiStatus.VERIFIED)
                          .order_by("id").values_list("id", flat=True))
    for act, q in QUOTA.items():
        take = min(q, len(pools[act]))
        shortfall += q - take
        picked = rng.sample(pools[act], take)
        sample += [(act, i) for i in picked]
        pools[act] = [i for i in pools[act] if i not in picked]
    if shortfall:
        rest = [(a, i) for a, ids in pools.items() for i in ids]
        sample += rng.sample(rest, shortfall)

    (OUT / "hindi_spot_check").mkdir(parents=True, exist_ok=True)
    sheet = ["# Hindi spot-check sheet", "",
             f"Seed {SEED}, strata {QUOTA}, shortfall redistributed: {shortfall}.", ""]
    records = []
    splits = {}
    for act, sid in sample:
        s = Section.objects.get(id=sid)
        if act not in splits:
            pdf = Path(settings_pdf_dir()) / hi.ACT_FILES[act]
            data = hi.extract_pages(act, pdf)
            eng = list(Section.objects.filter(act__code=act))
            exp = sorted({e.section_number for e in eng}, key=hi._natural)
            rep = split_sections(data["pages"], exp, {e.section_number: e.heading for e in eng},
                                 indent=data["indent"])
            splits[act] = (pdf, rep)
        pdf, rep = splits[act]
        p = rep.sections[s.section_number]
        doc = fitz.open(str(pdf))
        crops = []
        for n in range(p.page_start, p.page_end + 1):
            page = doc[n]
            top = p.y_start - 6 if n == p.page_start else 55
            bottom = (p.y_end - 2) if (n == p.page_end and p.y_end) else 770
            clip = fitz.Rect(0, max(0, top), page.rect.width, min(page.rect.height, bottom))
            pix = page.get_pixmap(dpi=DPI, clip=clip, colorspace=fitz.csGRAY)
            crops.append(Image.frombytes("L", (pix.width, pix.height), pix.samples))
        w = max(c.width for c in crops)
        img = Image.new("L", (w, sum(c.height for c in crops) + 8 * (len(crops) - 1)), 255)
        y = 0
        for c in crops:
            img.paste(c, (0, y)); y += c.height + 8
        key = f"{act}_{s.section_number}"
        img.save(OUT / "hindi_spot_check" / f"{key}.png")
        records.append({"key": key, "id": sid, "act": act, "number": s.section_number,
                        "source": s.hindi_source, "words": len(s.text_hi.split())})
        sheet += [f"## {key} (id {sid}, {s.hindi_source}, {len(s.text_hi.split())} words)", "",
                  f"Title: {s.title_hi}", "", "```", s.text_hi, "```", ""]
    (OUT / "hindi_spot_check_sample.json").write_text(
        json.dumps({"seed": SEED, "quota": QUOTA, "shortfall": shortfall, "sample": records},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "hindi_spot_check_sheet.md").write_text("\n".join(sheet), encoding="utf-8")
    print(f"{len(records)} sections drawn; images in {OUT / 'hindi_spot_check'}")


def settings_pdf_dir():
    from django.conf import settings
    return settings.HINDI_PDF_DIR


def score():
    res = json.loads((OUT / "hindi_spot_check_result.json").read_text(encoding="utf-8"))
    res.pop("_criteria", None)
    sample = json.loads((OUT / "hindi_spot_check_sample.json").read_text(encoding="utf-8"))["sample"]
    keys = [r["key"] for r in sample]
    n = len(keys)
    k = sum(1 for key in keys if res[key]["pass"])
    words = sum(res[key]["words"] for key in keys)
    werr = sum(len(res[key]["errors"]) for key in keys)
    by_act = {}
    for r in sample:
        a = by_act.setdefault(r["act"], [0, 0])
        a[0] += res[r["key"]]["pass"]; a[1] += 1
    out = {"sections": n, "passed": k, "pass_rate": round(k / n, 3), "wilson95": wilson(k, n),
           "by_act": by_act, "words_checked": words, "word_errors": werr,
           "word_accuracy": round(1 - werr / words, 4) if words else None}
    print(json.dumps(out, indent=2, ensure_ascii=False))
    (OUT / "hindi_spot_check_score.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--score", action="store_true")
    a = ap.parse_args()
    score() if a.score else draw()
