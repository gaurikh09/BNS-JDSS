"""
management command: build_legal_index
──────────────────────────────────────
Builds the BM25 + FAISS retrieval indexes from sections stored in the DB.

Usage
-----
    python manage.py build_legal_index
    python manage.py build_legal_index --acts BNS BNSS BSA
    python manage.py build_legal_index --force     # rebuild even if exists
    python manage.py build_legal_index --dry-run   # report stats only
    python manage.py build_legal_index --hindi-only [--force]
        # build only the separate Hindi index (data/faiss_index_hi); the
        # English index and Section.indexed are not touched

Prerequisites
-------------
1. Run ingest_legal_sources.py to populate the DB.
2. Install faiss-cpu (optional but recommended):
       pip install faiss-cpu==1.8.0
   Without faiss-cpu only the BM25 index is built and retrieval is
   keyword-only.

Output
------
Reports counts, index location, and which components were built.
Marks each indexed Section with indexed=True in the database.
"""

from django.core.management.base import BaseCommand, CommandError

from apps.retrieval import services
from apps.retrieval.services import build_persistent_index
from apps.legal_sources.models import Section, Act


class Command(BaseCommand):
    help = "Build BM25 + FAISS retrieval indexes from the legal knowledge base."

    def add_arguments(self, parser):
        parser.add_argument(
            "--acts",
            nargs="+",
            metavar="CODE",
            default=None,
            help="Act codes to index (e.g. BNS BNSS BSA). Defaults to all.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            default=False,
            help="Rebuild the index even if it already exists on disk.",
        )
        parser.add_argument(
            "--granularity",
            choices=["window", "section", "chunk"],
            default="window",
            help="Index per ~1800-char window of each section (default), one "
                 "passage per section, or per retrieval chunk.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            default=False,
            help="Report what would be indexed without writing to disk.",
        )

        parser.add_argument(
            "--hindi-only",
            action="store_true",
            default=False,
            help="Build only the Hindi index from verified Hindi text; "
                 "the English index is not rebuilt.",
        )

    def handle(self, *args, **options):
        if options["hindi_only"]:
            result = services.build_hindi_index(force=options["force"])
            for key, value in result.items():
                self.stdout.write(f"  {key}: {value}")
            if not result.get("success"):
                raise CommandError("Hindi index build failed: " + "; ".join(result.get("errors", [])))
            return
        acts       = options["acts"]
        force      = options["force"]
        dry_run    = options["dry_run"]

        self.stdout.write(self.style.MIGRATE_HEADING("BNS-JDSS Legal Index Builder"))
        self.stdout.write(f"  Act filter : {acts or 'ALL'}")
        self.stdout.write(f"  Force rebuild: {force}")

        # Count what we have in DB
        qs = Section.objects.select_related("act")
        if acts:
            qs = qs.filter(act__code__in=[a.upper() for a in acts])
        total = qs.count()
        self.stdout.write(f"  Sections in DB matching filter: {total}")

        if total == 0:
            raise CommandError(
                "No sections found. Run: python scripts/ingest_legal_sources.py"
            )

        if dry_run:
            self.stdout.write(self.style.WARNING("DRY-RUN — no index written."))
            self.stdout.write(f"  Would index {total} sections.")
            for act in Act.objects.all():
                n = qs.filter(act=act).count()
                if n:
                    self.stdout.write(f"    {act.code}: {n} sections")
            return

        self.stdout.write("\nBuilding index...")
        result = build_persistent_index(
            act_codes=acts, force=force, granularity=options["granularity"],
        )

        if result.get("message"):
            self.stdout.write(self.style.WARNING(f"  {result['message']}"))
            return

        for err in result.get("errors", []):
            self.stdout.write(self.style.WARNING(f"  WARNING: {err}"))

        if result["success"]:
            self.stdout.write(self.style.SUCCESS(
                f"\n  Index built successfully."
            ))
            self.stdout.write(f"  Sections indexed : {result['section_count']}")
            self.stdout.write(f"  FAISS built      : {result.get('faiss_built', False)}")
            self.stdout.write(f"  BM25 built       : {result.get('bm25_built', False)}")
            self.stdout.write(f"  Index path       : {result['index_path']}")

            if not result.get("faiss_built"):
                self.stdout.write(self.style.WARNING(
                    "\n  FAISS not built — install faiss-cpu for vector search:\n"
                    "  pip install faiss-cpu==1.8.0\n"
                    "  Keyword-only (BM25) retrieval is active."
                ))
        else:
            raise CommandError(
                "Index build failed. Errors:\n"
                + "\n".join(result.get("errors", ["Unknown error"]))
            )
