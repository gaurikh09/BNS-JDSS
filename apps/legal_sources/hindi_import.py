"""
apps.legal_sources.hindi_import
───────────────────────────────
Orchestration for importing the official Hindi text of BNS / BNSS / BSA.

    extract_pages()   PDF -> per-page lines (text layer if it is usable
                      Unicode, otherwise Tesseract hin OCR), cached on disk
    build_records()   split into sections, match by number, apply the checks
    write_records()   compare-then-write of the Hindi columns only

English columns are never written: rows are changed with
QuerySet.update(<Hindi fields>), which also leaves updated_at alone.
"""
import hashlib
import json
import logging
import os
import re
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ai.extraction import hindi_ocr
from ai.extraction.hindi_ocr import Line, PageResult
from ai.extraction.hindi_quality import HindiReason, check_section, probe_page
from ai.extraction.hindi_sections import SplitReport, split_sections

logger = logging.getLogger(__name__)

ACT_FILES = {"BNS": "bns_hi.pdf", "BNSS": "bnss_hi.pdf", "BSA": "bsa_hi.pdf"}
CACHE_VERSION = "v3"
MIN_PDF_BYTES = 10 * 1024
MAX_PDF_BYTES = 200 * 1024 * 1024

HINDI_FIELDS = (
    "title_hi", "text_hi", "hindi_status", "hindi_reason", "hindi_source",
    "hindi_extraction_method", "hindi_ocr_confidence",
)


class HindiImportError(Exception):
    pass


@dataclass
class ActReport:
    act: str
    pdf: str = ""
    pdf_sha256: str = ""
    pages: int = 0
    methods: Dict[str, int] = field(default_factory=dict)       # pages per method
    probe: Dict[str, object] = field(default_factory=dict)
    counts: Dict[str, int] = field(default_factory=dict)
    english_count: int = 0
    flagged: List[Dict] = field(default_factory=list)            # non-verified rows
    advisory: List[Dict] = field(default_factory=list)           # verified rows with advisory codes
    hindi_without_english: List[Dict] = field(default_factory=list)
    ignored_candidates: List[Dict] = field(default_factory=list)
    rows_changed: int = 0
    error: str = ""

    def to_dict(self) -> Dict:
        return self.__dict__.copy()


# ── Backup gate ──────────────────────────────────────────────────────

def backup_record_path() -> Path:
    return Path(getattr(settings, "HINDI_BACKUP_RECORD",
                        Path(settings.BASE_DIR) / "data" / "backups" / "LAST_HINDI_BACKUP.json"))


def check_backup() -> str:
    """Return the backup path from the record, or raise HindiImportError."""
    rec = backup_record_path()
    if not rec.exists():
        raise HindiImportError("no DB backup record: run with --backup or scripts/backup_db.py first")
    data = json.loads(rec.read_text(encoding="utf-8"))
    path = data.get("backup_path", "")
    if not path or not Path(path).exists():
        raise HindiImportError(f"backup file named in {rec} does not exist: run with --backup")
    return path


def make_backup() -> str:
    import importlib.util
    script = Path(settings.BASE_DIR) / "scripts" / "backup_db.py"
    spec = importlib.util.spec_from_file_location("backup_db", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    db = Path(settings.DATABASES["default"]["NAME"])
    return str(mod.make_backup(db, backup_record_path().parent))


# ── Extraction ───────────────────────────────────────────────────────

def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_pdf(path: Path) -> None:
    size = path.stat().st_size
    if not (MIN_PDF_BYTES <= size <= MAX_PDF_BYTES):
        raise HindiImportError(f"{path.name}: size {size} bytes outside 10 KB..200 MB")
    with open(path, "rb") as f:
        if f.read(5) != b"%PDF-":
            raise HindiImportError(f"{path.name}: not a PDF (missing %PDF header)")


def text_layer_page(page, indent: float) -> PageResult:
    """Lines from a usable Unicode text layer (no OCR)."""
    body_left, body_right = indent - 30, indent + 340
    side = hindi_ocr.heading_side(page)
    lines: List[Line] = []
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            text = "".join(s["text"] for s in ln["spans"]).strip()
            x0, y0, x1, y1 = ln["bbox"]
            if not text or y1 < hindi_ocr.HEADER_BOTTOM_PT or y0 > hindi_ocr.FOOTER_TOP_PT:
                continue
            cx = (x0 + x1) / 2
            zone = "body" if body_left <= cx <= body_right else (
                "heading" if (cx < body_left) == (side == "left") else "margin")
            lines.append(Line(zone, x0, y0, x1, y1, text, []))
    return PageResult(page.number, body_left, body_right, side,
                      hindi_ocr.page_anchors(page, indent), lines)


def extract_pages(
    act_code: str,
    pdf_path: Path,
    *,
    force: bool = False,
    force_ocr: bool = False,
    workers: int = 4,
    progress: Optional[Callable[[str], None]] = None,
) -> Dict:
    """
    Returns {"pages": [PageResult], "sha256", "page_count", "indent",
    "methods": {page_no: method}, "probe": summary}. Uses the cache unless
    force/force_ocr.
    """
    import fitz

    validate_pdf(pdf_path)
    sha = _sha256(pdf_path)
    cache_dir = Path(getattr(settings, "HINDI_EXTRACT_CACHE", Path(settings.BASE_DIR) / "data" / "hindi_extract"))
    cache = cache_dir / f"{act_code.lower()}_{sha[:12]}_{CACHE_VERSION}.json"
    if cache.exists() and not (force or force_ocr):
        data = json.loads(cache.read_text(encoding="utf-8"))
        # line texts are rebuilt from the raw OCR words, so rule changes need no re-OCR
        data["pages"] = [hindi_ocr.finalise_page(PageResult.from_dict(p)) for p in data["pages"]]
        data["methods"] = {int(k): v for k, v in data["methods"].items()}
        _reread_numbers(pdf_path, data, cache.with_name(cache.stem + "_numbers3.json"), workers)
        return data

    try:
        doc = fitz.open(str(pdf_path))
    except Exception as exc:
        raise HindiImportError(f"cannot open {pdf_path.name}: {exc}") from exc
    indent = hindi_ocr.section_number_indent(doc)
    if indent is None:
        raise HindiImportError(f"{pdf_path.name}: no bold section numbers found in the text layer")

    probes, methods = {}, {}
    for page in doc:
        pr = probe_page(page.get_text())
        probes[page.number] = pr
        methods[page.number] = "text" if (pr.verdict == "unicode_ok" and not force_ocr) else "ocr"
    ocr_pages = [n for n, m in methods.items() if m == "ocr"]

    cmd = getattr(settings, "TESSERACT_CMD", "tesseract")
    tessdata = str(getattr(settings, "TESSDATA_DIR", "") or "")
    if ocr_pages and not hindi_ocr.tesseract_has_hindi(cmd, tessdata):
        raise HindiImportError(
            f"Tesseract with 'hin' data not found (TESSERACT_CMD={cmd}, TESSDATA_DIR={tessdata}). "
            "Install Tesseract 5 and hin.traineddata from tessdata_best.")

    results: Dict[int, PageResult] = {}
    for n, m in methods.items():
        if m == "text":
            results[n] = text_layer_page(doc[n], indent)
    if ocr_pages:
        with ProcessPoolExecutor(max_workers=max(1, workers)) as ex:
            futs = {n: ex.submit(hindi_ocr.extract_page, str(pdf_path), n, indent, cmd, tessdata)
                    for n in ocr_pages}
            for i, (n, fut) in enumerate(futs.items(), 1):
                try:
                    results[n] = PageResult.from_dict(fut.result())
                except Exception as exc:   # page-level failure is recoverable
                    logger.warning("OCR failed on %s page %d: %s", act_code, n, exc)
                    results[n] = PageResult(n, indent - 30, indent + 340, "right",
                                            hindi_ocr.page_anchors(doc[n], indent), [], str(exc))
                if progress and i % 20 == 0:
                    progress(f"  {act_code}: OCR {i}/{len(ocr_pages)} pages")

    verdicts: Dict[str, int] = {}
    for p in probes.values():
        verdicts[p.verdict] = verdicts.get(p.verdict, 0) + 1
    all_text = "".join(doc[n].get_text() for n in range(min(5, doc.page_count)))
    probe_summary = {
        "verdicts": verdicts,
        "mean_devanagari_share_text_layer": round(sum(p.share for p in probes.values()) / max(1, len(probes)), 4),
        "devanagari_codepoints_text_layer": sum(1 for pg in doc for c in pg.get_text() if 0x0900 <= ord(c) <= 0x097F),
        "marker_hits_text_layer": probe_page(all_text).markers,
    }
    data = {
        "act": act_code, "sha256": sha, "page_count": doc.page_count, "indent": indent,
        "methods": methods, "probe": probe_summary,
        "pages": [results[n] for n in sorted(results)],
    }
    cache.parent.mkdir(parents=True, exist_ok=True)
    out = dict(data, pages=[p.to_dict() for p in data["pages"]])
    cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    _reread_numbers(pdf_path, data, cache.with_name(cache.stem + "_numbers3.json"), workers)
    return data


def _reread_numbers(pdf_path: Path, data: Dict, cache: Path, workers: int) -> None:
    """
    Re-read the number at the start of each section-number-indent line with
    Tesseract 'eng' and a digit whitelist, cached per page, then apply it.
    """
    indent = data["indent"]
    readings: Dict[str, Dict[str, str]] = {}
    if cache.exists():
        readings = json.loads(cache.read_text(encoding="utf-8"))
    todo = {}
    for p in data["pages"]:
        if data["methods"].get(p.page_no) != "ocr" or str(p.page_no) in readings:
            continue
        cands = hindi_ocr.number_candidates(p, indent)
        if cands:
            todo[p.page_no] = cands
        else:
            readings[str(p.page_no)] = {}
    if todo:
        cmd = getattr(settings, "TESSERACT_CMD", "tesseract")
        tessdata = str(getattr(settings, "TESSDATA_DIR", "") or "")
        with ProcessPoolExecutor(max_workers=max(1, workers)) as ex:
            futs = {n: ex.submit(hindi_ocr.read_numbers, str(pdf_path), n, [b for _, b in c], cmd, tessdata)
                    for n, c in todo.items()}
            for n, fut in futs.items():
                try:
                    nums = fut.result()
                except Exception as exc:
                    logger.warning("number re-read failed on page %d: %s", n, exc)
                    continue
                readings[str(n)] = {k: v for (k, _), v in zip(todo[n], nums)}
        cache.write_text(json.dumps(readings), encoding="utf-8")
    for p in data["pages"]:
        hindi_ocr.apply_numbers(p, indent, readings.get(str(p.page_no), {}))


# ── Records ──────────────────────────────────────────────────────────

def record_hash(rec: Dict) -> str:
    payload = json.dumps({k: rec[k] for k in HINDI_FIELDS}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_records(
    act_code: str,
    pdf_name: str,
    pages: Sequence[PageResult],
    english: Sequence,                  # Section rows of this act
    methods: Optional[Dict[int, str]] = None,
    report: Optional[ActReport] = None,
    indent: Optional[float] = None,
) -> Dict[int, Dict]:
    """Return {section_id: record} for every English section of the act."""
    methods = methods or {}
    report = report or ActReport(act=act_code)
    english = list(english)
    expected = sorted({s.section_number for s in english}, key=_natural)
    by_number = {s.section_number: s for s in english}
    split: SplitReport = split_sections(pages, expected, {s.section_number: s.heading for s in english},
                                       indent=indent)
    failed_pages = {p.page_no for p in pages if p.error}

    records: Dict[int, Dict] = {}
    for s in english:
        num = s.section_number
        parsed = split.sections.get(num)
        rec = {k: "" for k in HINDI_FIELDS}
        rec["hindi_ocr_confidence"] = None
        if parsed is None:
            reason = HindiReason.SKIPPED_IN_SEQUENCE if num in split.skipped else HindiReason.NO_NUMBER
            rec.update(hindi_status="missing", hindi_reason=reason)
            report.flagged.append({"number": num, "status": "missing", "reasons": [reason]})
        else:
            span = range(parsed.page_start, parsed.page_end + 1)
            method = "ocr" if any(methods.get(n, "ocr") == "ocr" for n in span) else "text"
            status, reasons = check_section(parsed.text, parsed.title, s.statutory_text, method,
                                            parsed.confs)
            if failed_pages & set(span) and status == "verified":
                status, reasons = "needs_review", [HindiReason.OCR_FAILED]
            # tightening after the spot check: a later line that starts with the
            # next section's number means that section was merged into this one
            pos = expected.index(num)
            nxt = expected[pos + 1] if pos + 1 < len(expected) else None
            if status == "verified" and nxt and re.search(
                    rf"(?m)^\s*{re.escape(nxt)}\s?[.,]\s", parsed.text.split("\n", 1)[-1]
                    if "\n" in parsed.text else ""):
                status, reasons = "unmatched", [HindiReason.MERGED_SECTIONS]
            rec.update(
                hindi_status=status,
                hindi_reason=reasons[0] if reasons else "",
                hindi_source=f"{pdf_name} p.{parsed.page_start + 1}-{parsed.page_end + 1}",
                hindi_extraction_method=method,
                hindi_ocr_confidence=parsed.ocr_conf if method == "ocr" else None,
            )
            if status == "verified":
                rec.update(title_hi=parsed.title, text_hi=parsed.text)
                if reasons:
                    report.advisory.append({"number": num, "reasons": reasons})
            else:
                report.flagged.append({"number": num, "status": status, "reasons": reasons,
                                       "source": rec["hindi_source"],
                                       "excerpt": parsed.text[:200]})
        records[s.id] = rec

    for num, page_no, why in split.ignored_candidates:
        if num not in by_number:
            report.hindi_without_english.append(
                {"number": num, "page": page_no + 1, "reason": HindiReason.NO_ENGLISH_SECTION})
        else:
            report.ignored_candidates.append({"number": num, "page": page_no + 1, "reason": why})

    counts = {"verified": 0, "needs_review": 0, "missing": 0, "unmatched": 0}
    for rec in records.values():
        counts[rec["hindi_status"]] += 1
    report.counts = counts
    report.english_count = len(english)
    if sum(counts.values()) != len(english):
        raise HindiImportError(f"{act_code}: status counts {counts} do not add up to {len(english)}")
    return records


def write_records(records: Dict[int, Dict], dry_run: bool = False) -> int:
    """Compare-then-write. Returns the number of rows changed (or that would change)."""
    from apps.legal_sources.models import Section

    stored = dict(Section.objects.filter(id__in=list(records)).values_list("id", "hindi_content_hash"))
    changed = {sid: rec for sid, rec in records.items() if stored.get(sid) != record_hash(rec)}
    if dry_run or not changed:
        return len(changed)
    now = timezone.now()
    with transaction.atomic():
        for sid, rec in changed.items():
            Section.objects.filter(pk=sid).update(
                **rec, hindi_content_hash=record_hash(rec), hindi_imported_at=now)
    return len(changed)


def _natural(n: str):
    import re
    m = re.match(r"(\d+)(.*)", n)
    return (int(m.group(1)), m.group(2)) if m else (10 ** 6, n)


def hindi_field_checksum(act_codes: Optional[Sequence[str]] = None) -> str:
    """SHA-256 over all Hindi fields, for the idempotency report."""
    from apps.legal_sources.models import Section
    qs = Section.objects.order_by("id")
    if act_codes:
        qs = qs.filter(act__code__in=list(act_codes))
    h = hashlib.sha256()
    for row in qs.values_list("id", *HINDI_FIELDS, "hindi_content_hash"):
        h.update(json.dumps(row, ensure_ascii=False, default=str).encode("utf-8"))
    return h.hexdigest()


def default_workers() -> int:
    return max(1, min(6, (os.cpu_count() or 2) - 1))
