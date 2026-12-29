"""
config.frontend_views
──────────────────────
Thin Django views that serve the Bootstrap 5 frontend templates.
Each view renders a template from templates/frontend/ — no API logic here.

All views are public (the SPA handles auth via JWT in the browser).
The API endpoints remain behind JWT auth as implemented in earlier phases.
"""

from pathlib import Path

from django.conf import settings
from django.shortcuts import render

# The project's own scripts and styles. Their newest modification time is
# added to the asset URLs (?v=...) so browsers fetch a changed file instead of
# serving a stale cached copy.
_ASSETS = ("js/api.js", "js/nav.js", "js/i18n.js", "css/bns-jdss.css")


def asset_version() -> str:
    newest = 0
    for rel in _ASSETS:
        try:
            newest = max(newest, int((Path(settings.BASE_DIR) / "static" / rel).stat().st_mtime))
        except OSError:
            pass
    return str(newest)


def render_page(template_name):
    """Return a callable view function that renders the given template."""
    def view(request, **kwargs):
        return render(request, f"frontend/{template_name}.html",
                      {"asset_version": asset_version()})
    return view


# Build urlpatterns for all frontend pages
from django.urls import path

urlpatterns = [
    path("",                          render_page("dashboard")),
    path("login/",                    render_page("login")),
    path("cases/",                     render_page("cases_list")),
    path("cases/new/",                 render_page("case_new")),
    path("cases/<uuid:cid>/",          render_page("case_detail")),
    path("cases/<uuid:cid>/timeline/", render_page("case_timeline")),
    path("documents/",                 render_page("documents")),
    path("documents/<uuid:did>/",      render_page("documents")),
    path("legal-search/",              render_page("legal_search")),
    path("evidence/",                   render_page("evidence")),
    path("evidence/<uuid:eid>/",        render_page("evidence")),
    path("witnesses/",                  render_page("witnesses")),
    path("submissions/",                render_page("submissions")),
    path("analysis/",                   render_page("analysis")),
    path("reports/",                    render_page("reports")),
    path("review/",                     render_page("review")),
    path("audit/",                      render_page("audit")),
    path("datasets/",                    render_page("datasets")),
    path("admin-config/",               render_page("admin_config")),
    path("profile/",                    render_page("profile")),
]
