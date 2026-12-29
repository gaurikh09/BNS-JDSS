"""Section splitting and matching on small synthetic OCR page fixtures."""
from ai.extraction.hindi_ocr import Anchor, Line, PageResult
from ai.extraction.hindi_sections import join_heading, page_starts, split_sections

L, R = 143.0, 499.0          # body column
INDENT = 167.0               # section-number indent


def body(y, text, x0=L, x1=R):
    return Line("body", x0, y, x1, y + 12, text, [95.0])


def head(y, text):
    return Line("heading", 72, y, 108, y + 10, text, [90.0])


def page(no, lines, anchors=()):
    return PageResult(no, L, R, "left", [Anchor(n, y, y + 12, INDENT) for n, y in anchors], list(lines))


def test_basic_split_heading_and_joining():
    p = page(0, [
        body(100, "1. (1) इस अधिनियम का संक्षिप्त नाम भारतीय न्याय संहिता है ।", x0=INDENT),
        body(115, "(2) यह उस तारीख को प्रवृत्त होगा, जो केन्द्रीय सरकार", x0=INDENT),
        body(130, "नियत करे ।"),
        body(150, "2. इस संहिता में, जब तक कि संदर्भ से अन्यथा अपेक्षित न हो,--", x0=INDENT),
        head(100, "संक्षिप्त नाम और"),
        head(112, "प्रारंभ ।"),
        head(150, "परिभाषाएं ।"),
    ], anchors=[("1", 100), ("2", 150)])
    rep = split_sections([p], ["1", "2"])
    s1 = rep.sections["1"]
    assert s1.title == "संक्षिप्त नाम और प्रारंभ"
    assert s1.text.split("\n")[1] == "(2) यह उस तारीख को प्रवृत्त होगा, जो केन्द्रीय सरकार नियत करे ।"
    assert rep.sections["2"].title == "परिभाषाएं"


def test_in_section_list_item_is_not_a_split():
    # "3." printed at the section indent inside open section 2, with no marginal
    # heading and no bold text-layer number: it stays body text of section 2.
    p = page(0, [
        body(100, "2. परिभाषाएं इस प्रकार हैं :--", x0=INDENT),
        body(115, "3. यह एक सूची मद है जो धारा 2 के भीतर है ।", x0=INDENT),
        body(140, "3. अगली धारा का पाठ ।", x0=INDENT),
        head(100, "परिभाषाएं ।"),
        head(140, "अगली धारा ।"),
    ], anchors=[("2", 100)])
    rep = split_sections([p], ["2", "3"], indent=INDENT)
    assert "सूची मद" in rep.sections["2"].text
    assert rep.sections["3"].text == "3. अगली धारा का पाठ ।"
    assert ("3", 0, "ocr_number_without_heading") in rep.ignored_candidates


def test_jump_without_heading_is_body_text():
    p = page(0, [
        body(100, "2. परिभाषाएं इस प्रकार हैं :--", x0=INDENT),
        body(115, "5. यह सूची मद है, धारा नहीं ।", x0=INDENT),
        body(140, "3. अगली धारा का पाठ ।", x0=INDENT),
        head(100, "परिभाषाएं ।"),
        head(140, "अगली धारा ।"),
    ], anchors=[("2", 100)])
    rep = split_sections([p], ["2", "3", "4", "5"], indent=INDENT)
    assert "5." in rep.sections["2"].text
    assert rep.sections["3"].text.startswith("3.")
    assert ("5", 0, "jump_without_heading") in rep.ignored_candidates


def test_skip_with_heading_marks_missing():
    p = page(0, [
        body(100, "1. पहली धारा का पाठ ।", x0=INDENT),
        body(140, "3. तीसरी धारा का पाठ ।", x0=INDENT),
        head(140, "तीसरी धारा ।"),
    ], anchors=[("1", 100), ("3", 140)])
    rep = split_sections([p], ["1", "2", "3"])
    assert rep.skipped == {"2": "heading_shape"}
    assert "3" in rep.sections


def test_backwards_and_repeat_are_ignored():
    p = page(0, [
        body(100, "1. पहली धारा ।", x0=INDENT),
        body(120, "1. फिर से वही संख्या ।", x0=INDENT),
        body(140, "2. दूसरी धारा ।", x0=INDENT),
    ], anchors=[("1", 100), ("1", 120), ("2", 140)])
    rep = split_sections([p], ["1", "2"])
    assert ("1", 0, "repeat_or_backwards") in rep.ignored_candidates
    assert "फिर से" in rep.sections["1"].text


def test_chapter_heading_removed_and_page_break_joined():
    p0 = page(0, [
        body(100, "1. पहली धारा का पाठ जो अगले", x0=INDENT),
        body(700, "अध्याय 2", x0=300, x1=345),
        body(715, "अपराधों के विषय में", x0=260, x1=380),
    ], anchors=[("1", 100)])
    p1 = page(1, [
        body(60, "2. दूसरी धारा ।", x0=INDENT),
    ], anchors=[("2", 60)])
    rep = split_sections([p0, p1], ["1", "2"])
    assert "अध्याय" not in rep.sections["1"].text
    assert rep.sections["1"].page_start == 0


def test_text_spans_pages():
    p0 = page(0, [body(100, "1. पहली धारा का पाठ जो", x0=INDENT)], anchors=[("1", 100)])
    p1 = page(1, [body(60, "अगले पृष्ठ पर जारी है ।"), body(90, "2. दूसरी ।", x0=INDENT)],
              anchors=[("2", 90)])
    rep = split_sections([p0, p1], ["1", "2"])
    assert rep.sections["1"].text == "1. पहली धारा का पाठ जो अगले पृष्ठ पर जारी है ।"
    assert (rep.sections["1"].page_start, rep.sections["1"].page_end) == (0, 1)


def test_provisos_and_explanations_keep_their_lines():
    p = page(0, [
        body(100, "1. मुख्य पाठ यहां है", x0=INDENT),
        body(115, "परन्तु यह कि यह परंतुक है ।"),
        body(130, "स्पष्टीकरण--यह स्पष्टीकरण है ।"),
    ], anchors=[("1", 100)])
    text = split_sections([p], ["1"]).sections["1"].text
    assert text.split("\n") == ["1. मुख्य पाठ यहां है", "परन्तु यह कि यह परंतुक है ।",
                                "स्पष्टीकरण--यह स्पष्टीकरण है ।"]


def test_ocr_number_lines_are_candidates_when_text_layer_lacks_them():
    p = page(0, [
        body(100, "130. जो कोई, कोई अंगविक्षेप करता है ।", x0=INDENT + 1),
        body(120, "(क) यह खंड है ।", x0=190),
        body(140, "131. दूसरी धारा ।", x0=INDENT),
        head(100, "हमला ।"),
        head(140, "गंभीर प्रकोपन ।"),
    ])
    starts = [a.number for a in page_starts(p, INDENT)]
    assert starts == ["130", "131"]
    rep = split_sections([p], ["130", "131"], indent=INDENT)
    assert set(rep.sections) == {"130", "131"}


def test_hindi_digit_section_numbers_are_normalised_for_matching():
    from ai.extraction.hindi_quality import normalise_hindi
    assert normalise_hindi("१०३") == "103"


def test_devanagari_letter_suffix_is_not_accepted():
    p = page(0, [body(100, "103क. ऐसा पाठ ।", x0=INDENT)])
    assert page_starts(p, INDENT) == []


def test_last_section_cut_at_schedule():
    p = page(0, [
        body(100, "1. अंतिम धारा ।", x0=INDENT),
        body(130, "प्रथम अनुसूची", x0=INDENT),
        body(150, "प्ररूप सं. 1", x0=INDENT),
    ], anchors=[("1", 100)])
    assert split_sections([p], ["1"]).sections["1"].text == "1. अंतिम धारा ।"


def test_join_heading_drops_ocr_periods_and_danda():
    assert join_heading(["संक्षिप्त. नाम,", "प्रारम्भ. और", "लागू होना ।"]) == "संक्षिप्त नाम, प्रारम्भ और लागू होना"
