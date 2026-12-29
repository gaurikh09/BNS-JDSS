"""
accounts.permissions
─────────────────────
Custom DRF permission classes used across all apps.
"""

from rest_framework.permissions import BasePermission

from .models import UserRole


class IsAdminRole(BasePermission):
    """Allows access only to users with the ADMIN role."""

    message = "This action requires Administrator role."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.role == UserRole.ADMIN
        )


class IsProsecution(BasePermission):
    """Allows access to PROSECUTION and ADMIN roles."""

    message = "This action requires Prosecution Representative role."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.role in (UserRole.PROSECUTION, UserRole.ADMIN)
        )


class IsDefence(BasePermission):
    """Allows access to DEFENCE and ADMIN roles."""

    message = "This action requires Defence Representative role."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.role in (UserRole.DEFENCE, UserRole.ADMIN)
        )


class IsReviewer(BasePermission):
    """Allows access to REVIEWER and ADMIN roles."""

    message = "This action requires Authorised Reviewer role."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.role in (UserRole.REVIEWER, UserRole.ADMIN)
        )


class CanUploadDocuments(BasePermission):
    """PROSECUTION, DEFENCE, and ADMIN may upload documents."""

    message = "Your role does not permit document uploads."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.can_upload_documents()
        )


class CanReview(BasePermission):
    """Only REVIEWER and ADMIN may accept/reject AI findings."""

    message = "Your role does not permit reviewing AI findings."

    def has_permission(self, request, view):
        return (
            request.user
            and request.user.is_authenticated
            and request.user.can_review()
        )


class IsOwnerOrAdmin(BasePermission):
    """Object-level: user must be the resource owner or an admin."""

    message = "You do not have permission to access this resource."

    def has_object_permission(self, request, view, obj):
        if not request.user or not request.user.is_authenticated:
            return False
        if request.user.role == UserRole.ADMIN:
            return True
        # Expects the object to have an 'owner' or 'created_by' attribute
        owner = getattr(obj, "created_by", None) or getattr(obj, "owner", None)
        return owner == request.user
