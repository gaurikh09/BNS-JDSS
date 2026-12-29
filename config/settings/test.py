"""
BNS-JDSS  –  Test settings
Uses an in-memory SQLite database for fast, isolated test runs.
"""

from .base import *  # noqa: F401, F403

DEBUG = False

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

# Use a predictable secret key in tests
SECRET_KEY = "test-secret-key-not-for-production"

# Speed up password hashing in tests
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

# Use mock LLM backend in all tests
LLM_BACKEND = "mock"

# Keep tests free of large model downloads and slow CPU inference, even when
# .env enables them for the running app.
EMBEDDING_MODEL = ""
RERANKER_MODEL = ""

# Silence logging during tests
LOGGING = {
    "version": 1,
    "disable_existing_loggers": True,
    "handlers": {"null": {"class": "logging.NullHandler"}},
    "root": {"handlers": ["null"]},
}

# Store uploaded files in a temp directory during tests
import tempfile  # noqa: E402
MEDIA_ROOT = tempfile.mkdtemp()

# Never read the real Hindi index or backup record in tests
HINDI_INDEX_PATH = tempfile.mkdtemp()
HINDI_BACKUP_RECORD = str(Path(tempfile.mkdtemp()) / "LAST_HINDI_BACKUP.json")
HINDI_EXTRACT_CACHE = tempfile.mkdtemp()
