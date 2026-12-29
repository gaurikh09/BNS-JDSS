"""
Create one HindiSectionReview row per Section. Idempotent: existing rows are
never changed, and nothing is ever approved here.

    python manage.py seed_hindi_reviews
"""
from django.core.management.base import BaseCommand

from apps.hindi_review import services
from apps.hindi_review.models import HindiSectionReview, ReviewStatus


class Command(BaseCommand):
    help = "Seed Hindi review rows (flagged sections with OCR text, auto-verified as optional checks)."

    def handle(self, *args, **options):
        created = services.seed_reviews(log=lambda m: self.stdout.write(m))
        total = HindiSectionReview.objects.count()
        approved = HindiSectionReview.objects.filter(status=ReviewStatus.APPROVED).count()
        self.stdout.write(
            f"created flagged={created['flagged']} auto_verified={created['auto_verified']}; "
            f"rows now {total}, approved {approved}")
