"""
audit.middleware
─────────────────
Thread-local middleware that stores request.user for the audit signal
handlers so they know who triggered each model change.

Add 'apps.audit.middleware.AuditMiddleware' to MIDDLEWARE in settings.
"""

from .signals import set_current_user, clear_current_user


class AuditMiddleware:
    """Store the current user in thread-local storage for audit signals."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Set the current user before the view runs
        user = getattr(request, "user", None)
        if user and user.is_authenticated:
            set_current_user(user)
        else:
            clear_current_user()

        response = self.get_response(request)

        # Clean up after the response
        clear_current_user()
        return response
