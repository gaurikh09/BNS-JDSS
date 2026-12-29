"""
cases.permissions
──────────────────
Object-level permission helpers for the cases app.
"""

from apps.accounts.models import UserRole
from rest_framework.permissions import BasePermission, SAFE_METHODS


class CanAccessCase(BasePermission):
    """
    Object-level check.  Rules:
    - ADMIN and REVIEWER can access any case.
    - PROSECUTION / DEFENCE / RESEARCH can access cases they created or
      cases where they are listed as a party representative.
    - Unauthenticated users: no access.
    """

    message = "You do not have permission to access this case."

    def has_permission(self, request, view):
        return request.user and request.user.is_authenticated

    def has_object_permission(self, request, view, obj):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.role in (UserRole.ADMIN, UserRole.REVIEWER):
            return True
        if request.method in SAFE_METHODS:
            # Creator, assigned counsel, or anyone who filed in the case
            return user_can_access_case(user, obj)
        # Changes: creator only, and never a research account
        return user.role != UserRole.RESEARCH and obj.created_by_id == user.id


def _participant_case_ids(user):
    """Subquery of case ids where the user filed a document or a submission.
    Defence counsel file into a case the prosecution registered, so filing
    makes them a participant of that case."""
    from apps.documents.models import CaseDocument
    from apps.submissions.models import Submission
    # order_by() clears the models' default ordering, which SQLite rejects in a UNION
    return (CaseDocument.objects.filter(uploader=user).order_by().values("case_id")
            .union(Submission.objects.filter(filed_by=user).order_by().values("case_id")))


def user_can_access_case(user, case) -> bool:
    """Access rule for views that reach a case indirectly (documents,
    analyses, reports). ADMIN and REVIEWER see every case; everyone else
    sees cases they created or filed a document or submission in."""
    if not user or not user.is_authenticated or case is None:
        return False
    if user.role in (UserRole.ADMIN, UserRole.REVIEWER):
        return True
    if case.created_by_id == user.id:
        return True
    if case.counsel.filter(id=user.id).exists():
        return True
    from apps.documents.models import CaseDocument
    from apps.submissions.models import Submission
    return (CaseDocument.objects.filter(case=case, uploader=user).exists()
            or Submission.objects.filter(case=case, filed_by=user).exists())


def accessible_cases_filter(user, prefix="case__"):
    """Q object limiting rows to cases the user may see (same rule as
    user_can_access_case). No restriction for ADMIN/REVIEWER."""
    from django.db.models import Q
    if user.role in (UserRole.ADMIN, UserRole.REVIEWER):
        return Q()
    ids = [row["case_id"] for row in _participant_case_ids(user)]
    ids += list(user.cases_as_counsel.values_list("id", flat=True))
    return Q(**{f"{prefix}created_by": user}) | Q(**{f"{prefix}id__in": ids})


class CanModifyCase(BasePermission):
    """Only ADMIN may modify case metadata after creation."""

    message = "Only administrators may modify case metadata."

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return request.user and request.user.is_authenticated
        return (
            request.user
            and request.user.is_authenticated
            and request.user.role == UserRole.ADMIN
        )
