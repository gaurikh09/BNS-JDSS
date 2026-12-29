"""
manage.py import_hindi_sections
───────────────────────────────
Import the official Hindi text of BNS / BNSS / BSA from pdfs/hindi/ into the
Hindi columns of Section. Idempotent: a second run with the same inputs
changes no rows. English columns are never written.

    manage.py import_hindi_sections [--acts BNS BNSS BSA] [--pdf-dir pdfs/hindi]
        [--dry-run] [--force] [--ocr] [--backup] [--build-index]
        [--report data/validation/hindi_import_report.json] [--csv PATH] [--workers N]

Acts are processed and committed one at a time. An error in one act leaves
the acts already committed in place, and the command exits non-zero at the end.
"""
import csv
import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.legal_sources import hindi_import as hi
from apps.legal_sources.models import Section

VALID_ACTS = tuple(hi.ACT_FILES)


class Command(BaseCommand):
    help = "Import official Hindi section text (OCR or text layer) into Section Hindi fields."

    def add_arguments(self, parser):
        parser.add_argument("--acts", nargs="+", default=list(VALID_ACTS))
        parser.add_argument("--pdf-dir", default=str(getattr(settings, "HINDI_PDF_DIR", "pdfs/hindi")))
        parser.add_argument("--dry-run", action="store_true", help="extract and check, write nothing")
        parser.add_argument("--force", action="store_true", help="ignore the extraction cache")
        parser.add_argument("--ocr", action="store_true", help="OCR every page, ignore the text-layer probe")
        parser.add_argument("--backup", action="store_true", help="back up the SQLite DB first")
        parser.add_argument("--build-index", action="store_true", help="rebuild the Hindi index afterwards")
        parser.add_argument("--report", default="data/validation/hindi_import_report.json")
        parser.add_argument("--csv", default="")
        parser.add_argument("--workers", type=int, default=hi.default_workers())

    def _inside_project(self, p: str) -> Path:
        root = Path(settings.BASE_DIR).resolve()
        path = (root / p).resolve() if not Path(p).is_absolute() else Path(p).resolve()
        if root != path and root not in path.parents:
            raise CommandError(f"path must be inside the project: {p}")
        return path

    def handle(self, *args, **opts):
        acts = [a.upper() for a in opts["acts"]]
        bad = [a for a in acts if a not in VALID_ACTS]
        if bad:
            raise CommandError(f"unknown act(s) {bad}; valid: {', '.join(VALID_ACTS)}")
        pdf_dir = Path(opts["pdf_dir"])
        if not pdf_dir.is_absolute():
            pdf_dir = Path(settings.BASE_DIR) / pdf_dir
        if not pdf_dir.is_dir():
            raise CommandError(f"--pdf-dir does not exist: {pdf_dir}")
        report_path = self._inside_project(opts["report"]) if opts["report"] else None
        csv_path = self._inside_project(opts["csv"]) if opts["csv"] else None
        dry = opts["dry_run"]

        backup = ""
        if not dry:
            try:
                backup = hi.make_backup() if opts["backup"] else hi.check_backup()
            except hi.HindiImportError as exc:
                raise CommandError(str(exc))
            self.stdout.write(f"DB backup: {backup}")

        before = hi.hindi_field_checksum(acts)
        reports, failed, total_changed = [], [], 0
        for code in acts:
            rep = hi.ActReport(act=code, pdf=hi.ACT_FILES[code])
            pdf = pdf_dir / hi.ACT_FILES[code]
            try:
                if not pdf.exists():
                    raise hi.HindiImportError(f"{pdf.name} not found in {pdf_dir}")
                self.stdout.write(f"{code}: extracting {pdf.name} ...")
                data = hi.extract_pages(code, pdf, force=opts["force"], force_ocr=opts["ocr"],
                                        workers=opts["workers"], progress=self.stdout.write)
                rep.pdf_sha256, rep.pages, rep.probe = data["sha256"], data["page_count"], data["probe"]
                for m in data["methods"].values():
                    rep.methods[m] = rep.methods.get(m, 0) + 1
                english = Section.objects.filter(act__code=code).only(
                    "id", "section_number", "heading", "statutory_text")
                records = hi.build_records(code, pdf.name, data["pages"], english, data["methods"], rep,
                                           indent=data["indent"])
                rep.rows_changed = hi.write_records(records, dry_run=dry)
                total_changed += rep.rows_changed
            except hi.HindiImportError as exc:
                rep.error = str(exc)
                failed.append(code)
                self.stderr.write(self.style.ERROR(f"{code}: {exc}"))
            except Exception as exc:  # DB errors: this act rolled back, others kept
                rep.error = f"{type(exc).__name__}: {exc}"
                failed.append(code)
                self.stderr.write(self.style.ERROR(f"{code}: {rep.error}"))
            reports.append(rep)
            self._print_act(rep)

        after = hi.hindi_field_checksum(acts)
        if dry:
            self.stdout.write(f"DRY-RUN: 0 rows written ({total_changed} would change)")
        elif total_changed == 0 and before == after:
            self.stdout.write("rows changed: 0, DB unchanged")
        else:
            self.stdout.write(f"rows changed: {total_changed}")
        self.stdout.write(f"Hindi field checksum: {after}")

        if opts["build_index"] and not dry and not failed:
            from apps.retrieval.services import build_hindi_index
            res = build_hindi_index(force=True)
            self.stdout.write(f"Hindi index: {json.dumps(res, ensure_ascii=False)}")
        elif total_changed and not dry:
            self.stdout.write("Hindi index stale, run `manage.py build_legal_index --hindi-only --force`")

        payload = {"backup": backup, "dry_run": dry, "rows_changed": total_changed,
                   "hindi_field_checksum": after, "acts": [r.to_dict() for r in reports]}
        if report_path:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            with open(report_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            self.stdout.write(f"Report: {report_path}")
        if csv_path:
            csv_path.parent.mkdir(parents=True, exist_ok=True)
            with open(csv_path, "w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(["act", "number", "status", "reasons"])
                for r in reports:
                    for x in r.flagged:
                        w.writerow([r.act, x["number"], x["status"], ";".join(x["reasons"])])
        if failed:
            raise CommandError(f"failed acts: {', '.join(failed)}")

    def _print_act(self, rep: hi.ActReport):
        if rep.error:
            return
        c = rep.counts
        self.stdout.write(
            f"{rep.act}: verified {c.get('verified', 0)}/{rep.english_count}, "
            f"needs_review {c.get('needs_review', 0)}, missing {c.get('missing', 0)}, "
            f"unmatched {c.get('unmatched', 0)} | pages by method {rep.methods} | "
            f"rows changed {rep.rows_changed}")
        for x in rep.flagged[:50]:
            self.stdout.write(f"  {rep.act} {x['number']}: {x['status']} ({', '.join(x['reasons'])})")
        if len(rep.flagged) > 50:
            self.stdout.write(f"  ... {len(rep.flagged) - 50} more in the report")
        for x in rep.hindi_without_english:
            self.stdout.write(f"  Hindi-only {rep.act} {x['number']} p.{x['page']}: {x['reason']}")
