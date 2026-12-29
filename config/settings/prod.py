"""
BNS-JDSS - production-style settings (single server, PostgreSQL).

Use with: DJANGO_SETTINGS_MODULE=config.settings.prod
See docs/DEPLOYMENT.md. This is a research prototype; these settings make a
demo server safer, they do not make the system fit for real judicial use.
"""
from decouple import config

from .base import *  # noqa: F401, F403

DEBUG = False

if SECRET_KEY.startswith("insecure-"):  # noqa: F405
    raise RuntimeError("Set SECRET_KEY in the environment for production settings.")

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": config("POSTGRES_DB", default="bns_jdss"),
        "USER": config("POSTGRES_USER", default="bns_jdss"),
        "PASSWORD": config("POSTGRES_PASSWORD", default=""),
        "HOST": config("POSTGRES_HOST", default="127.0.0.1"),
        "PORT": config("POSTGRES_PORT", default="5432"),
        "CONN_MAX_AGE": 60,
    }
}

# HTTPS behind a reverse proxy (nginx / Caddy) that sets X-Forwarded-Proto
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = config("SECURE_SSL_REDIRECT", default=True, cast=bool)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = config("SECURE_HSTS_SECONDS", default=0, cast=int)
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# Uploaded case files: keep them out of the web root and limit request size
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {
        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(BASE_DIR / "data" / "server.log"),  # noqa: F405
            "maxBytes": 10 * 1024 * 1024, "backupCount": 5, "formatter": "plain",
        },
    },
    "root": {"handlers": ["file"], "level": "INFO"},
}
