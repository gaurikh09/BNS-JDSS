"""
BNS-JDSS  –  Base Django settings
Shared by all environments. Environment-specific files import from here.
"""

import os
from pathlib import Path
from datetime import timedelta
from decouple import config, Csv

# ── Paths ─────────────────────────────────────────────────────────────
# BASE_DIR points to the bns-jdss/ project root (where manage.py lives).
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# ── Security ──────────────────────────────────────────────────────────
SECRET_KEY = config("SECRET_KEY", default="insecure-default-key-change-in-env")
DEBUG = config("DEBUG", default=False, cast=bool)
ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="127.0.0.1,localhost", cast=Csv())

# ── Application definition ────────────────────────────────────────────
DJANGO_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "rest_framework",
    "rest_framework_simplejwt",
    "corsheaders",
    "drf_spectacular",
    "django_filters",
]

LOCAL_APPS = [
    "apps.accounts",
    "apps.cases",
    "apps.documents",
    "apps.legal_sources",
    "apps.retrieval",
    "apps.evidence",
    "apps.witnesses",
    "apps.submissions",
    "apps.analysis",
    "apps.reports",
    "apps.reviews",
    "apps.audit",
    "apps.datasets",
    "apps.hindi_review",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

# ── Middleware ────────────────────────────────────────────────────────
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.audit.middleware.AuditMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.template.context_processors.i18n",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# ── Custom user model ─────────────────────────────────────────────────
AUTH_USER_MODEL = "accounts.User"

# ── Password validation ───────────────────────────────────────────────
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ── Internationalization ───────────────────────────────────────────────
LANGUAGE_CODE = "en"
# Interface languages (Django i18n). The choice is kept in the django_language
# cookie by the set_language view; stored data and API field names never change.
LANGUAGES = [("en", "English"), ("hi", "हिंदी")]
LOCALE_PATHS = [BASE_DIR / "locale"]
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

# ── Static and media files ─────────────────────────────────────────────
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / config("STATIC_ROOT", default="staticfiles")
STATICFILES_DIRS = [
    BASE_DIR / "static",
]

MEDIA_URL = config("MEDIA_URL", default="/media/")
MEDIA_ROOT = BASE_DIR / config("MEDIA_ROOT", default="media")

# ── Default primary key ────────────────────────────────────────────────
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ── Django REST Framework ──────────────────────────────────────────────
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
}

# ── SimpleJWT ─────────────────────────────────────────────────────────
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        minutes=config("JWT_ACCESS_TOKEN_LIFETIME", default=60, cast=int)
    ),
    "REFRESH_TOKEN_LIFETIME": timedelta(
        days=config("JWT_REFRESH_TOKEN_LIFETIME", default=7, cast=int)
    ),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": False,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# ── CORS ──────────────────────────────────────────────────────────────
CORS_ALLOWED_ORIGINS = config(
    "CORS_ALLOWED_ORIGINS",
    default="http://localhost:3000,http://127.0.0.1:3000",
    cast=Csv(),
)

# ── drf-spectacular (API docs) ─────────────────────────────────────────
SPECTACULAR_SETTINGS = {
    "TITLE": "BNS-JDSS API",
    "DESCRIPTION": (
        "Bharatiya Nyaya Sanhita Judicial Decision Support System — "
        "educational research prototype API. "
        "All AI outputs are decision-support only, not legally binding."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

# ── AI / LLM configuration ─────────────────────────────────────────────
LLM_BACKEND = config("LLM_BACKEND", default="mock")
LLM_MODEL_PATH = config("LLM_MODEL_PATH", default="")
LLM_CONTEXT_LENGTH = config("LLM_CONTEXT_LENGTH", default=4096, cast=int)
LLM_API_URL = config("LLM_API_URL", default="")
LLM_API_KEY = config("LLM_API_KEY", default="")
LLM_MODEL_NAME = config("LLM_MODEL_NAME", default="")
LLM_TIMEOUT = config("LLM_TIMEOUT", default=60, cast=int)
LLM_JSON_MODE = config("LLM_JSON_MODE", default=False, cast=bool)
LLM_ANALYSIS_MAX_TOKENS = config("LLM_ANALYSIS_MAX_TOKENS", default=4096, cast=int)
LLM_EXTRACTION_MAX_TOKENS = config("LLM_EXTRACTION_MAX_TOKENS", default=4096, cast=int)

EMBEDDING_MODEL = config("EMBEDDING_MODEL", default="")
FAISS_INDEX_PATH = config("FAISS_INDEX_PATH", default=str(BASE_DIR / "data" / "faiss_index"))

# Optional cross-encoder re-ranker applied to the top candidates of hybrid
# search. Empty string disables it. Example: BAAI/bge-reranker-v2-m3
# Load the embedding model, indexes and re-ranker in the background when the
# server starts, so the first search is not slow. Off by default.
RETRIEVAL_WARMUP = config("RETRIEVAL_WARMUP", default=False, cast=bool)
RERANKER_MODEL = config("RERANKER_MODEL", default="")
# Optional token-classification model that adds PERSON / ORGANIZATION / LOCATION
# entities to the rule-based legal NER. Empty disables it. Example: dslim/bert-base-NER
NER_MODEL = config("NER_MODEL", default="")
RERANK_CANDIDATES = config("RERANK_CANDIDATES", default=10, cast=int)  # 10 matched 20 in MRR at half the cost
# Load the embedding model and re-ranker in float16 on a CUDA GPU (about half
# the memory: 2.3 GB instead of 4.7 GB for both). Off by default: on the
# held-out set it moved one query (MRR 0.836 -> 0.821). Ignored on CPU.
GPU_FP16 = config("GPU_FP16", default=False, cast=bool)
# Device for the embedding model and re-ranker: "" = GPU if available, or
# "cpu" / "cuda". Use "cpu" when a local LLM needs the whole GPU: an 8 GB GPU
# cannot hold both the retrieval models (4.7 GB) and an 8B LLM (6.9 GB).
RETRIEVAL_DEVICE = config("RETRIEVAL_DEVICE", default="")
# Quantize the re-ranker to int8 on CPU (faster, small score change)
RERANKER_QUANTIZE = config("RERANKER_QUANTIZE", default=False, cast=bool)
# Share of the final score taken from the re-ranker (1.0 = re-ranker only).
# 0.25 was chosen on the dev set by scripts/eval_reranker.py.
RERANK_BLEND = config("RERANK_BLEND", default=0.25, cast=float)

# ── Official Hindi section text (docs/HINDI_DATA.md) ──
# Separate Hindi BM25 + FAISS index, so the English index never changes.
HINDI_INDEX_PATH = config("HINDI_INDEX_PATH", default=str(BASE_DIR / "data" / "faiss_index_hi"))
# Kill switch: False makes Devanagari queries use only the English index.
HINDI_RETRIEVAL_ENABLED = config("HINDI_RETRIEVAL_ENABLED", default=True, cast=bool)
HINDI_PDF_DIR = config("HINDI_PDF_DIR", default=str(BASE_DIR / "pdfs" / "hindi"))
TESSERACT_CMD = config("TESSERACT_CMD", default=r"C:\Program Files\Tesseract-OCR\tesseract.exe")
# Folder holding hin.traineddata (tessdata_best); "" = Tesseract's own tessdata
TESSDATA_DIR = config("TESSDATA_DIR", default=str(BASE_DIR / "data" / "tessdata"))

USE_OCR = config("USE_OCR", default=False, cast=bool)
# EasyOCR language codes, comma-separated (e.g. "en,hi")
# "hi" in the list sends scanned PDFs to Tesseract (hin+eng) when its Hindi data is installed
OCR_LANGUAGES = config("OCR_LANGUAGES", default="en,hi", cast=Csv())
