"""
Rebuild the Hindi search index (same as `build_legal_index --hindi-only --force`)
and clear the "index needs rebuild" flag on the review queue.

    python manage.py rebuild_hindi_index
"""
from django.core.management import call_command
from django.core.management.base import BaseCommand

from apps.hindi_review import services


class Command(BaseCommand):
    help = "Rebuild the Hindi index after human approvals."

    def handle(self, *args, **options):
        try:
            call_command("build_legal_index", hindi_only=True, force=True, stdout=self.stdout)
            services.mark_index_rebuilt()
        finally:
            from apps.hindi_review.views import _rebuild_lock
            _rebuild_lock().unlink(missing_ok=True)
        self.stdout.write("Hindi index rebuilt.")
