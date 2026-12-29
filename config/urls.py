"""
BNS-JDSS  –  Root URL configuration
"""

from django.contrib import admin
from django.urls import path, include
from django.views.i18n import JavaScriptCatalog
from django.conf import settings
from django.conf.urls.static import static
from config.frontend_views import render_page
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
    SpectacularRedocView,
)

urlpatterns = [
    # Public landing page
    path("", render_page("landing")),

    # Interface language: POST /i18n/setlang/ (set_language) and the JS catalog
    path("i18n/", include("django.conf.urls.i18n")),
    path("jsi18n/", JavaScriptCatalog.as_view(packages=[]), name="javascript-catalog"),
    # Django admin
    path("admin/", admin.site.urls),

    # API v1
    path("api/auth/", include("apps.accounts.urls")),
    path("api/cases/", include("apps.cases.urls")),
    path("api/documents/", include("apps.documents.urls")),
    path("api/legal-sources/", include("apps.legal_sources.urls")),
    path("api/retrieval/",     include("apps.retrieval.urls")),
    path("api/evidence/", include("apps.evidence.urls")),
    path("api/witnesses/", include("apps.witnesses.urls")),
    path("api/submissions/", include("apps.submissions.urls")),
    path("api/analysis/", include("apps.analysis.urls")),
    path("api/reports/", include("apps.reports.urls")),
    path("api/reviews/", include("apps.reviews.urls")),
    path("api/audit/", include("apps.audit.urls")),
    path("api/datasets/", include("apps.datasets.urls")),
    path("hindi-review/", include("apps.hindi_review.urls")),

    # API schema and documentation
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),

    # Frontend pages (Bootstrap 5 SPA)
    path("app/", include(("config.frontend_views", "frontend"), namespace="frontend")),
]

# Serve media files during development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
