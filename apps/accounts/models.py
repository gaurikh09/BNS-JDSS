"""
accounts.models
────────────────
Custom User model with a role field for BNS-JDSS.

Roles
-----
ADMIN        – full access; user management
PROSECUTION  – can register cases, upload prosecution documents, submit petitions
DEFENCE      – can upload defence documents, submit defence petitions
REVIEWER     – authorised human reviewer (judge / senior official in the prototype)
RESEARCH     – read-only demo access; cannot upload or modify
"""

from django.contrib.auth.models import AbstractUser
from django.db import models


class UserRole(models.TextChoices):
    ADMIN = "ADMIN", "Administrator"
    PROSECUTION = "PROSECUTION", "Prosecution Representative"
    DEFENCE = "DEFENCE", "Defence Representative"
    REVIEWER = "REVIEWER", "Authorised Reviewer"
    RESEARCH = "RESEARCH", "Research / Demo"


class User(AbstractUser):
    """
    Extended user model.  All standard Django fields (username, email,
    first_name, last_name, password, is_staff, is_active …) are inherited.
    """

    role = models.CharField(
        max_length=20,
        choices=UserRole.choices,
        default=UserRole.RESEARCH,
        help_text="Role determines what actions this user may perform.",
    )
    organisation = models.CharField(
        max_length=255,
        blank=True,
        help_text="Law firm, court, police station, or institution.",
    )
    bar_registration = models.CharField(
        max_length=100,
        blank=True,
        help_text="Bar Council registration number (optional).",
    )

    class Meta:
        verbose_name = "user"
        verbose_name_plural = "users"
        ordering = ["username"]

    def __str__(self) -> str:
        return f"{self.username} ({self.get_role_display()})"

    # ── Convenience helpers ───────────────────────────────────────────

    @property
    def is_admin_role(self) -> bool:
        return self.role == UserRole.ADMIN

    @property
    def is_prosecution(self) -> bool:
        return self.role == UserRole.PROSECUTION

    @property
    def is_defence(self) -> bool:
        return self.role == UserRole.DEFENCE

    @property
    def is_reviewer(self) -> bool:
        return self.role == UserRole.REVIEWER

    @property
    def is_research(self) -> bool:
        return self.role == UserRole.RESEARCH

    def can_upload_documents(self) -> bool:
        """Prosecution, defence and admins may upload documents."""
        return self.role in (UserRole.ADMIN, UserRole.PROSECUTION, UserRole.DEFENCE)

    def can_review(self) -> bool:
        """Only reviewers and admins may accept/reject AI findings."""
        return self.role in (UserRole.ADMIN, UserRole.REVIEWER)

    def can_manage_users(self) -> bool:
        return self.role == UserRole.ADMIN
