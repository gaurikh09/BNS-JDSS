"""Model fields, migration, matching, idempotency and the import command."""
import hashlib
import json

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from ai.extraction.hindi_ocr import Anchor, Line, PageResult
from apps.legal_sources import hindi_import as hi
from apps.legal_sources.models import Act, HindiStatus, Section

INDENT = 167.0
GOOD_1 = ("1. (1) इस अधिनियम का संक्षिप्त नाम भारतीय न्याय संहिता, 2023 है । (2) यह उस तारीख को "
          "प्रवृत्त होगा, जो केन्द्रीय सरकार राजपत्र में अधिसूचना द्वारा नियत करे ।")
GOOD_2 = ("2. इस संहिता में, जब तक कि संदर्भ से अन्यथा अपेक्षित न हो, कार्य से कार्यों की आवली "
          "भी अभिप्रेत है और शिशु से अठारह वर्ष से कम आयु का कोई व्यक्ति अभिप्रेत है ।")


@pytest.fixture
def act(db):
    a = Act.objects.create(code="BNS", full_name="Bharatiya Nyaya Sanhita, 2023", year=2023)
    Section.objects.create(act=a, section_number="1", heading="Short title, commencement and application",
                           statutory_text="(1) This Act may be called the Bharatiya Nyaya Sanhita, 2023. "
                                          "(2) It shall come into force on such date as the Central "
                                          "Government may appoint.")
    Section.objects.create(act=a, section_number="2", heading="Definitions",
                           statutory_text="In this Sanhita, unless the context otherwise requires, act "
                                          "denotes as well a series of acts and child means any person "
                                          "below the age of eighteen years.")
    Section.objects.create(act=a, section_number="3", heading="General explanations",
                           statutory_text="Throughout this Sanhita every definition of an offence shall be "
                                          "understood subject to the exceptions.")
    return a


def _pages(second_text=GOOD_2, conf=95.0):
    def ln(y, text, zone="body", x0=INDENT):
        return Line(zone, x0, y, 499, y + 12, text, [conf] if zone == "body" else [90.0])
    return [PageResult(0, 143, 499, "left", [Anchor("1", 100, 112, INDENT), Anchor("2", 300, 312, INDENT)], [
        ln(100, GOOD_1), ln(300, second_text),
        ln(100, "संक्षिप्त नाम ।", "heading", 72), ln(300, "परिभाषाएं ।", "heading", 72),
    ])]


def _english_checksum():
    rows = Section.objects.order_by("id").values_list("section_number", "heading", "statutory_text", "updated_at")
    return hashlib.sha256(json.dumps(list(rows), default=str).encode()).hexdigest()


def test_defaults_and_display_gate(act):
    s = Section.objects.get(section_number="1")
    assert (s.title_hi, s.text_hi, s.hindi_status) == ("", "", HindiStatus.MISSING)
    assert not s.hindi_display_ok
    assert set(HindiStatus.values) == {"verified", "needs_review", "missing", "unmatched"}


def test_no_missing_migrations(db):
    call_command("makemigrations", "--check", "--dry-run", verbosity=0)


def test_build_records_matching_and_reconciliation(act):
    rep = hi.ActReport(act="BNS")
    recs = hi.build_records("BNS", "bns_hi.pdf", _pages(), Section.objects.filter(act=act), {0: "ocr"}, rep,
                            indent=INDENT)
    by_num = {Section.objects.get(id=k).section_number: v for k, v in recs.items()}
    assert by_num["1"]["hindi_status"] == "verified"
    assert by_num["1"]["title_hi"] == "संक्षिप्त नाम"
    assert by_num["1"]["hindi_source"] == "bns_hi.pdf p.1-1"
    assert by_num["3"]["hindi_status"] == "missing" and by_num["3"]["hindi_reason"] == "no_number"
    assert rep.counts == {"verified": 2, "needs_review": 0, "missing": 1, "unmatched": 0}
    assert sum(rep.counts.values()) == rep.english_count == 3


def test_needs_review_has_empty_text(act):
    rep = hi.ActReport(act="BNS")
    recs = hi.build_records("BNS", "bns_hi.pdf", _pages(second_text="2. tks dksbZ gR;k djsxk og"),
                            Section.objects.filter(act=act), {0: "ocr"}, rep)
    rec = recs[Section.objects.get(section_number="2").id]
    assert rec["hindi_status"] == "needs_review"
    assert rec["text_hi"] == "" and rec["title_hi"] == ""
    assert rec["hindi_source"]  # stored for the report


def test_low_ocr_confidence_flags(act):
    rep = hi.ActReport(act="BNS")
    recs = hi.build_records("BNS", "x.pdf", _pages(conf=40.0), Section.objects.filter(act=act), {0: "ocr"}, rep)
    assert {r["hindi_reason"] for r in recs.values()} >= {"low_ocr_confidence"}


def test_write_is_idempotent_and_english_untouched(act):
    before = _english_checksum()
    recs = hi.build_records("BNS", "bns_hi.pdf", _pages(), Section.objects.filter(act=act), {0: "ocr"})
    assert hi.write_records(recs) == 3
    first = hi.hindi_field_checksum()
    assert hi.write_records(recs) == 0
    assert hi.hindi_field_checksum() == first
    assert _english_checksum() == before
    assert Section.objects.count() == 3
    assert Section.objects.get(section_number="1").hindi_display_ok


def test_dry_run_writes_nothing(act):
    recs = hi.build_records("BNS", "bns_hi.pdf", _pages(), Section.objects.filter(act=act), {0: "ocr"})
    assert hi.write_records(recs, dry_run=True) == 3
    assert not Section.objects.exclude(hindi_content_hash="").exists()


def _fake_extract(monkeypatch):
    def fake(act_code, pdf_path, **kw):
        return {"pages": _pages(), "sha256": "x" * 64, "page_count": 1, "indent": INDENT,
                "methods": {0: "ocr"}, "probe": {"verdicts": {"empty": 1}}}
    monkeypatch.setattr(hi, "extract_pages", fake)


def _pdf_dir(tmp_path):
    (tmp_path / "bns_hi.pdf").write_bytes(b"%PDF-1.7 fixture")
    return str(tmp_path)


def test_command_refuses_without_backup(act, monkeypatch, tmp_path):
    _fake_extract(monkeypatch)
    with pytest.raises(CommandError, match="backup"):
        call_command("import_hindi_sections", "--acts", "BNS", "--pdf-dir", _pdf_dir(tmp_path), "--report", "")


def test_command_dry_run_and_idempotent_second_run(act, monkeypatch, tmp_path, settings, capsys):
    _fake_extract(monkeypatch)
    pdf_dir = _pdf_dir(tmp_path)
    call_command("import_hindi_sections", "--acts", "BNS", "--pdf-dir", pdf_dir, "--dry-run", "--report", "")
    assert "DRY-RUN: 0 rows written" in capsys.readouterr().out
    assert not Section.objects.exclude(hindi_content_hash="").exists()

    backup = tmp_path / "db_backup.sqlite3"
    backup.write_bytes(b"x")
    record = tmp_path / "LAST_HINDI_BACKUP.json"
    record.write_text(json.dumps({"backup_path": str(backup)}), encoding="utf-8")
    settings.HINDI_BACKUP_RECORD = str(record)
    call_command("import_hindi_sections", "--acts", "BNS", "--pdf-dir", pdf_dir, "--report", "")
    out = capsys.readouterr().out
    assert "verified 2/3" in out and "rows changed: 3" in out
    call_command("import_hindi_sections", "--acts", "BNS", "--pdf-dir", pdf_dir, "--report", "")
    assert "rows changed: 0, DB unchanged" in capsys.readouterr().out


def test_command_rejects_unknown_act(db):
    with pytest.raises(CommandError, match="unknown act"):
        call_command("import_hindi_sections", "--acts", "IPC", "--dry-run")


def test_build_legal_index_hindi_only_does_not_build_english(db, monkeypatch):
    from apps.retrieval import services
    called = {"en": 0, "hi": 0}
    from apps.retrieval.management.commands import build_legal_index as cmd_mod
    monkeypatch.setattr(services, "build_persistent_index", lambda *a, **k: called.__setitem__("en", 1))
    monkeypatch.setattr(cmd_mod, "build_persistent_index", lambda *a, **k: called.__setitem__("en", 1))
    monkeypatch.setattr(services, "build_hindi_index",
                        lambda force=False: called.__setitem__("hi", 1) or {"success": True})
    call_command("build_legal_index", "--hindi-only")
    assert called == {"en": 0, "hi": 1}
