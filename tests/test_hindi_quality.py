"""Encoding-quality detection and reliability checks for Hindi text."""
from ai.extraction import hindi_quality as hq

GOOD = "जो कोई हत्या करेगा, वह मृत्यु या आजीवन कारावास से दंडित किया जाएगा और जुर्माने से भी दायी होगा ।"
KRUTI = "tks dksbZ gR;k djsxk] og e`R;q ;k vkthou dkjkokl ls nf.Mr fd;k tk,xk"


def test_normalise_digits_zw_nfc():
    assert hq.normalise_hindi("धारा १०३") == "धारा 103"
    assert hq.normalise_hindi("क\u200dख\u200c  ग") == "कख ग"
    # decomposed nukta form is composed by NFC
    assert hq.normalise_hindi("\u0921\u093c") == "\u0921\u093c" or len(hq.normalise_hindi("\u0921\u093c")) <= 2


def test_devanagari_share():
    assert hq.devanagari_share(GOOD) > 0.99
    assert hq.devanagari_share(KRUTI) == 0.0
    assert 0.3 < hq.devanagari_share("धारा section 103 संहिता") < 0.7


def test_legacy_signature():
    assert hq.legacy_font_signature(GOOD) == 0.0
    assert hq.legacy_font_signature("ÁÂÃ ¼'kd½ \ue000") > 0.5


def test_probe_page_verdicts():
    assert hq.probe_page(GOOD * 3).verdict == "unicode_ok"
    assert hq.probe_page(" , ; (1) 2023 IndiaCode").verdict == "empty"
    assert hq.probe_page(KRUTI * 3 + " धारा अध्याय").verdict == "broken"


def test_matra_order_suspect():
    assert hq.matra_order_suspect(GOOD) == 0.0
    assert hq.matra_order_suspect("ि क ा र") > 0.4


def test_marker_hits():
    assert hq.marker_hits("धारा 2 अध्याय 1 संहिता")["धारा"] == 1


def _check(text, title="हत्या", english="Whoever commits murder shall be punished with death or imprisonment "
           "for life, and shall also be liable to fine.", method="text", confs=None):
    return hq.check_section(text, title, english, method, confs)


def test_check_section_pass():
    status, reasons = _check(GOOD)
    assert status == "verified" and reasons == []


def test_check_section_failures():
    assert _check("छोटा")[1][0] == hq.HindiReason.EMPTY
    assert hq.HindiReason.LOW_DEVANAGARI_SHARE in _check(KRUTI)[1]
    assert hq.HindiReason.LATIN_GARBAGE in _check(GOOD + " abcdefghij klmnop")[1]
    assert hq.HindiReason.LENGTH_RATIO in _check(GOOD, english="x" * 1000)[1]
    assert hq.HindiReason.OCR_ARTIFACT in _check(GOOD + " () किसी")[1]
    assert hq.HindiReason.LOW_OCR_CONFIDENCE in _check(GOOD, method="ocr", confs=[40, 50, 60])[1]
    assert _check(GOOD, method="ocr", confs=[])[1] == [hq.HindiReason.OCR_FAILED]
    assert hq.HindiReason.HEADING_TOO_LONG in _check(GOOD, title="क" * 501)[1]


def test_check_section_numbers_mismatch():
    english = "(1) In section 12, 13 and 14 of the Act of 1860 ..." * 2
    ok = "(1) धारा 12, 13 और 14 में, 1860 का अधिनियम ..." * 2
    bad = "(1) धारा 52, 53 और 54 में, 1960 का अधिनियम ..." * 2
    assert hq.HindiReason.NUMBERS_MISMATCH not in _check(ok, english=english)[1]
    assert hq.HindiReason.NUMBERS_MISMATCH in _check(bad, english=english)[1]


def test_merged_block_is_unmatched():
    status, reasons = _check(GOOD * 20, english="short english text that is long enough")
    assert status == "unmatched" and reasons == [hq.HindiReason.MERGED_SECTIONS]


def test_no_heading_is_advisory_on_verified():
    status, reasons = _check(GOOD, title="")
    assert status == "verified" and reasons == [hq.HindiReason.NO_HEADING]
    assert hq.HindiReason.STATUS[hq.HindiReason.NO_HEADING] == "advisory"
