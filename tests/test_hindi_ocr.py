"""Tesseract TSV parsing, text-layer fusion and glyph fixes (no Tesseract needed)."""
import shutil
import subprocess

import pytest

from ai.extraction import hindi_ocr as ho

TSV = (
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
    "1\t1\t0\t0\t0\t0\t0\t0\t1000\t200\t-1\t\n"
    "5\t1\t1\t1\t1\t1\t0\t0\t50\t40\t91.5\t(|)\n"
    "5\t1\t1\t1\t1\t2\t60\t0\t80\t40\t95.0\tइस\n"
    "5\t1\t1\t1\t1\t3\t150\t0\t120\t40\t88.0\tसंहिता\n"
    "5\t1\t1\t1\t2\t1\t0\t50\t100\t40\t70.0\tदूवारा\n"
    "5\t1\t1\t1\t2\t2\t110\t50\t20\t40\t60.0\t|\n"
)


def test_parse_tsv_points_and_lines():
    lines = ho.parse_tsv(TSV, off_x=100.0, off_y=58.0, scale=300 / 72)
    assert [len(ln) for ln in lines] == [3, 2]
    w = lines[0][0]
    assert w.text == "(|)" and w.conf == 91.5
    assert abs(w.x0 - 100.0) < 1e-6 and abs(w.x1 - (100 + 50 * 72 / 300)) < 1e-6


def test_fusion_replaces_non_devanagari_token_with_text_layer():
    lines = ho.parse_tsv(TSV, 100.0, 58.0, 300 / 72)
    w = lines[0][0]
    tokens = [(w.x0, w.y0, w.x1, w.y1, "(1)")]
    ho.fuse_tokens(lines, tokens)
    assert lines[0][0].text == "(1)"


def test_fusion_keeps_ocr_when_text_layer_has_fewer_digits():
    w = ho.Word(167, 100, 182, 112, "73.", 90.0)
    ho.fuse_tokens([[w]], [(167, 100, 173, 112, "7"), (176, 100, 178, 112, ".")])
    assert w.text == "73."


def test_fusion_fixes_digits_inside_devanagari_word():
    w = ho.Word(167, 100, 260, 112, "स्पष्टीकरण 4--कूट", 90.0)
    ho.fuse_tokens([[w]], [(215, 100, 221, 112, "1")])
    assert w.text == "स्पष्टीकरण 1--कूट"


def test_fusion_inserts_dropped_digit_token():
    words = [ho.Word(100, 100, 150, 112, "धारा", 90.0), ho.Word(200, 100, 250, 112, "में", 90.0)]
    ho.fuse_tokens([words], [(160, 101, 185, 111, "103")])
    assert [w.text for w in words] == ["धारा", "103", "में"]


def test_glyph_fixes():
    assert ho.fix_ocr_glyphs("दूवारा किया |") == "द्वारा किया ।"
    assert ho.fix_ocr_glyphs("दोषसिदूध") == "दोषसिद्ध"
    assert ho.fix_ocr_glyphs("दूध") == "दूध"                 # word-initial kept
    assert ho.fix_ocr_glyphs("द्\u200cवारा") == "द्वारा"
    assert ho.fix_ocr_glyphs("सेवक दवारा अनधीनता") == "सेवक द्वारा अनधीनता"
    assert ho.fix_ocr_glyphs("दवा दी गई") == "दवा दी गई"          # the word दवा is kept
    assert ho.fix_ocr_glyphs("पोशाक के सद्श पोशाक, टोकन के सद्दश") == "पोशाक के सदृश पोशाक, टोकन के सदृश"
    assert ho.fix_ocr_glyphs("साइश्य ऐसा है") == "सादृश्य ऐसा है"
    assert ho.fix_ocr_glyphs("सम्पत्ति-चिहन") == "सम्पत्ति-चिह्न"
    assert ho.fix_ocr_glyphs("धारा 70 या धारा 7। के") == "धारा 70 या धारा 71 के"
    assert ho.fix_ocr_glyphs("किया जाएगा ।") == "किया जाएगा ।"
    assert ho.fix_ocr_glyphs("इष्टांत") == "दृष्टांत"


def test_finalise_page_rebuilds_lines_from_raw():
    raw = [{"label": "body", "lines": [[[143, 100, 160, 112, "(|)", 80.0], [165, 100, 200, 112, "इस", 95.0]]],
            "tokens": [[143, 100, 160, 112, "(1)"]]}]
    page = ho.PageResult(0, 143, 499, "left", [], [], "", raw)
    ho.finalise_page(page)
    assert page.lines[0].text == "(1) इस"
    assert page.lines[0].confs == [95.0]
    again = ho.PageResult.from_dict(page.to_dict())
    assert ho.finalise_page(again).lines[0].text == "(1) इस"


def test_run_tesseract_uses_argument_list(monkeypatch):
    calls = {}

    def fake_run(args, **kw):
        calls["args"], calls["kw"] = args, kw
        return subprocess.CompletedProcess(args, 0, TSV.encode("utf-8"), b"")

    monkeypatch.setattr(ho.subprocess, "run", fake_run)
    out = ho.run_tesseract(b"PNG", "tesseract", "tessdir", psm=6)
    assert out.startswith("level")
    assert calls["args"][:3] == ["tesseract", "--tessdata-dir", "tessdir"]
    assert "hin" in calls["args"] and "tsv" in calls["args"]
    assert "shell" not in calls["kw"]


def test_run_tesseract_retries_then_raises(monkeypatch):
    n = {"calls": 0}

    def fail(args, **kw):
        n["calls"] += 1
        return subprocess.CompletedProcess(args, 1, b"", b"boom")

    monkeypatch.setattr(ho.subprocess, "run", fail)
    with pytest.raises(RuntimeError):
        ho.run_tesseract(b"PNG", "tesseract")
    assert n["calls"] == 2


def _real_tesseract():
    from django.conf import settings
    cmd = getattr(settings, "TESSERACT_CMD", "")
    tessdata = str(getattr(settings, "TESSDATA_DIR", ""))
    if not (shutil.which(cmd) or (cmd and __import__("os").path.exists(cmd))):
        return None
    return (cmd, tessdata) if ho.tesseract_has_hindi(cmd, tessdata) else None


@pytest.mark.skipif(_real_tesseract() is None, reason="Tesseract with hin data not installed")
def test_real_ocr_single_line():
    from PIL import Image, ImageDraw, ImageFont
    import os
    font_path = next((p for p in (r"C:\Windows\Fonts\Nirmala.ttc", r"C:\Windows\Fonts\Nirmala.ttf")
                      if os.path.exists(p)), "")
    if not os.path.exists(font_path):
        pytest.skip("Nirmala UI font not available")
    img = Image.new("L", (900, 120), 255)
    ImageDraw.Draw(img).text((20, 20), "भारतीय न्याय संहिता", font=ImageFont.truetype(font_path, 60), fill=0)
    cmd, tessdata = _real_tesseract()
    lines = ho.parse_tsv(ho.run_tesseract(ho._png(img), cmd, tessdata, psm=7), 0, 0, 1)
    text = ho.fix_ocr_glyphs(" ".join(w.text for ln in lines for w in ln))
    assert "न्याय" in text
