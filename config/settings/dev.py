"""
BNS-JDSS  –  Development settings
Uses SQLite and enables Django debug toolbar-friendly configuration.
"""

from .base import *  # noqa: F401, F403
from decouple import config

DEBUG = True

# ── Database (SQLite for development) ─────────────────────────────────
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",  # noqa: F405
    }
}

# ── Email: print to console during dev ────────────────────────────────
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# ── Logging: print SQL queries in debug mode ──────────────────────────
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {"class": "logging.StreamHandler"},
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
    "loggers": {
        "django.db.backends": {
            "handlers": ["console"],
            "level": "WARNING",  # set to DEBUG to see SQL
            "propagate": False,
        },
    },
}
