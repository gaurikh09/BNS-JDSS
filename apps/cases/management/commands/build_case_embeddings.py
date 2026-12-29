"""build_case_embeddings: compute or refresh the cached case embeddings used by
the Similar Case Finder. Only cases whose source text changed are re-embedded
unless --force is given."""
from django.core.management.base import BaseCommand

from apps.cases.models import Case
from apps.cases.similar import ensure_embedding


class Command(BaseCommand):
    help = "Build or refresh case embeddings (bge-m3, same encoder as section search)."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Re-embed every case.")
        parser.add_argument("--case", action="append", default=[],
                            help="Limit to this case number (repeatable).")

    def handle(self, *args, **opts):
        qs = Case.objects.order_by("case_number")
        if opts["case"]:
            qs = qs.filter(case_number__in=opts["case"])
        done = skipped = 0
        for case in qs:
            _, recomputed = ensure_embedding(case, force=opts["force"])
            if recomputed:
                done += 1
                self.stdout.write(f"embedded  {case.case_number}")
            else:
                skipped += 1
        self.stdout.write(self.style.SUCCESS(f"{done} embedded, {skipped} up to date."))
