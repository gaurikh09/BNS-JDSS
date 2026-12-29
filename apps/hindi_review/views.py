"""
hindi_review.views
──────────────────
Session-authenticated HTML views for REVIEWER and ADMIN users. The rest of the
app logs in with JWT in the browser, so this screen has its own login page.
"""
import subprocess
import sys
from functools import wraps
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import LoginView, redirect_to_login
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.models import UserRole
from apps.legal_sources.models import HindiStatus

from . import services
from .models import HindiIndexState, HindiSectionReview, ReasonGroup, ReviewStatus

PAGE_SIZE = 50


class ReviewLoginView(LoginView):
    template_name = "hindi_review/login.html"
    redirect_authenticated_user = True


def reviewer_required(view):
    """Anonymous -> login page; any role except REVIEWER / ADMIN -> 403."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), reverse("hindi_review:login"))
        if not request.user.can_review():
            raise PermissionDenied("The Hindi review screen is for reviewer and admin roles.")
        return view(request, *args, **kwargs)
    return wrapper


def _rebuild_lock() -> Path:
    return Path(settings.BASE_DIR) / "data" / "hindi_rebuild.lock"


@reviewer_required
def queue(request):
    params = request.GET
    reviews = services.filtered_reviews(params)
    page = Paginator(reviews, PAGE_SIZE).get_page(params.get("page"))
    keep = params.copy()
    keep.pop("page", None)
    return render(request, "hindi_review/queue.html", {
        "page": page,
        "progress": services.progress(),
        "filters": {k: params.get(k, "") for k in ("act", "status", "reason", "q")},
        "querystring": keep.urlencode(),
        "acts": list(services.ACT_ORDER),
        "statuses": ReviewStatus.choices,
        "reasons": ReasonGroup.choices,
        "index_dirty": HindiIndexState.get().dirty,
        "rebuilding": _rebuild_lock().exists(),
        "is_admin": request.user.role == UserRole.ADMIN,
    })


def _parse_page(value):
    value = (value or "").strip()
    if not value:
        return None
    if not value.isdigit():
        raise services.ReviewError("Page numbers must be whole numbers.")
    return int(value)


@reviewer_required
def review(request, pk):
    obj = get_object_or_404(
        HindiSectionReview.objects.select_related("section", "section__act"), pk=pk)
    if request.method == "POST":
        action = request.POST.get("action", "")
        if action == "skip":
            nxt = services.next_pending(obj)
            return redirect("hindi_review:review", pk=nxt.pk) if nxt else redirect("hindi_review:queue")
        try:
            services.apply_action(
                obj, request.user, action,
                request.POST.get("title_hi", ""), request.POST.get("text_hi", ""),
                request.POST.get("note", ""),
                _parse_page(request.POST.get("page_start")), _parse_page(request.POST.get("page_end")))
        except services.ReviewError as exc:
            messages.error(request, str(exc))
            return redirect("hindi_review:review", pk=obj.pk)
        labels = {"save": "Draft saved.", "approve": "Approved. Hindi text written to the section.",
                  "reject": "Rejected.", "second_look": "Marked as needs second look."}
        messages.success(request, labels[action])
        if action == "save":
            return redirect("hindi_review:review", pk=obj.pk)
        nxt = services.next_pending(obj)
        return redirect("hindi_review:review", pk=nxt.pk) if nxt else redirect("hindi_review:queue")

    sec = obj.section
    try:
        total_pages = services.page_count(sec.act.code)
    except Exception:
        total_pages = 0
    hints = services.quality_hints(obj.title_hi, obj.text_hi, sec.statutory_text)
    return render(request, "hindi_review/review.html", {
        "r": obj, "section": sec, "orig": {"title": obj.ocr_title, "text": obj.ocr_text}, "hints": hints, "total_pages": total_pages,
        "pages_known": bool(obj.page_start), "first_page": obj.page_start or 1,
        "revisions": obj.revisions.select_related("actor")[:20],
        "can_merge_trim": obj.reason_group in (ReasonGroup.UNMATCHED, ReasonGroup.MISSING),
        "dpi": services.DEFAULT_DPI,
    })


@reviewer_required
def page_image(request, pk, page_no):
    obj = get_object_or_404(HindiSectionReview.objects.select_related("section__act"), pk=pk)
    try:
        dpi = int(request.GET.get("dpi", services.DEFAULT_DPI))
        path = services.render_page(obj.section.act.code, page_no, dpi)
    except (services.ReviewError, ValueError) as exc:
        raise Http404(str(exc))
    except FileNotFoundError:
        raise Http404("Hindi PDF not found.")
    return FileResponse(open(path, "rb"), content_type="image/png")


@reviewer_required
@require_POST
def hints(request, pk):
    obj = get_object_or_404(HindiSectionReview.objects.select_related("section"), pk=pk)
    return JsonResponse(services.quality_hints(
        request.POST.get("title_hi", ""), request.POST.get("text_hi", ""),
        obj.section.statutory_text))


@reviewer_required
def export(request):
    resp = HttpResponse(services.export_csv(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = 'attachment; filename="hindi_review_progress.csv"'
    resp.content = b"\xef\xbb\xbf" + resp.content    # BOM so Excel reads Devanagari
    return resp


@reviewer_required
@require_POST
def rebuild_index(request):
    if request.user.role != UserRole.ADMIN:
        raise PermissionDenied("Only admins can rebuild the Hindi index.")
    lock = _rebuild_lock()
    if lock.exists():
        messages.warning(request, "A Hindi index rebuild is already running.")
        return redirect("hindi_review:queue")
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("running", encoding="utf-8")
    log = open(Path(settings.BASE_DIR) / "data" / "hindi_rebuild.log", "wb")
    subprocess.Popen(
        [sys.executable, str(Path(settings.BASE_DIR) / "manage.py"), "rebuild_hindi_index"],
        stdout=log, stderr=subprocess.STDOUT, cwd=str(settings.BASE_DIR))
    messages.success(request, "Hindi index rebuild started. Reload this page in a few minutes.")
    return redirect("hindi_review:queue")
