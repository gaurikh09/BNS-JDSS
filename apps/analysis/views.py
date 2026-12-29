"""
analysis.views
───────────────
Case analysis API endpoints.

POST /api/analysis/run/
    Trigger a new versioned analysis for a case.
    Runs the full RAG pipeline synchronously in Phase 5.

GET  /api/analysis/?case=<uuid>
    List all analyses for a case (newest first).

GET  /api/analysis/<uuid>/
    Full analysis detail including all findings.

GET  /api/analysis/<uuid>/findings/
    Findings for a specific analysis, filterable by type.

POST /api/analysis/<uuid>/findings/<uuid>/review/
    Reviewer accepts, rejects, edits, or flags a finding.
"""

from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import CanReview
from apps.cases.models import Case
from apps.cases.permissions import accessible_cases_filter, user_can_access_case
from rest_framework.exceptions import PermissionDenied

from .models import AnalysisFinding, AnalysisStatus, CaseAnalysis
from .serializers import (
    AnalysisFindingSerializer,
    CaseAnalysisDetailSerializer,
    CaseAnalysisListSerializer,
    RunAnalysisSerializer,
)


class RunAnalysisView(APIView):
    """
    POST /api/analysis/run/
    Body: { "case": "<uuid>", "trigger": "MANUAL", "trigger_ref": "" }

    Runs the full RAG analysis pipeline and returns the new CaseAnalysis.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = RunAnalysisSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        case_id     = serializer.validated_data["case"]
        trigger     = serializer.validated_data.get("trigger", "MANUAL")
        trigger_ref = serializer.validated_data.get("trigger_ref", "")

        case = get_object_or_404(Case, id=case_id)
        if not user_can_access_case(request.user, case):
            raise PermissionDenied("You do not have permission to access this case.")

        # With a real LLM the pipeline takes minutes, so the frontend asks
        # for a background run and polls the detail endpoint.
        if str(request.data.get("background", "")).lower() in ("1", "true", "yes"):
            from .services import start_case_analysis_background
            analysis = start_case_analysis_background(
                case=case, trigger=trigger, trigger_ref=trigger_ref,
                requested_by=request.user,
            )
            return Response(
                CaseAnalysisListSerializer(analysis, context={"request": request}).data,
                status=status.HTTP_202_ACCEPTED,
            )

        from .services import run_case_analysis
        try:
            analysis = run_case_analysis(
                case=case,
                trigger=trigger,
                trigger_ref=trigger_ref,
                requested_by=request.user,
            )
        except Exception as exc:
            return Response(
                {"error": f"Analysis failed: {exc}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(
            CaseAnalysisDetailSerializer(analysis, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class CaseAnalysisListView(generics.ListAPIView):
    """GET /api/analysis/?case=<uuid>"""
    serializer_class   = CaseAnalysisListSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        from .services import recover_stale_analyses
        recover_stale_analyses()
        qs = CaseAnalysis.objects.select_related("case", "created_by")
        qs = qs.filter(accessible_cases_filter(self.request.user))
        case_id = self.request.query_params.get("case")
        if case_id:
            qs = qs.filter(case_id=case_id)
        stat = self.request.query_params.get("status")
        if stat:
            qs = qs.filter(status=stat.upper())
        return qs.order_by("-version")


class CaseAnalysisDetailView(generics.RetrieveAPIView):
    """GET /api/analysis/<uuid>/"""
    serializer_class   = CaseAnalysisDetailSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (CaseAnalysis.objects.prefetch_related("findings")
                .filter(accessible_cases_filter(self.request.user)))


class AnalysisFindingListView(generics.ListAPIView):
    """GET /api/analysis/<analysis_id>/findings/?type=DISPUTED_FACT"""
    serializer_class   = AnalysisFindingSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        analysis = get_object_or_404(
            CaseAnalysis.objects.filter(accessible_cases_filter(self.request.user)),
            id=self.kwargs["analysis_id"],
        )
        qs = AnalysisFinding.objects.filter(analysis=analysis)
        ftype = self.request.query_params.get("type")
        if ftype:
            qs = qs.filter(finding_type=ftype.upper())
        review = self.request.query_params.get("review_status")
        if review:
            qs = qs.filter(review_status=review.upper())
        return qs.order_by("sequence")


class ReviewFindingView(APIView):
    """
    POST /api/analysis/<analysis_id>/findings/<pk>/review/
    Body: { "review_status": "ACCEPTED"|"REJECTED"|"EDITED"|
                             "FLAGGED_HALLUCINATION"|"MARKED_UNCERTAIN",
            "reviewer_note": "..." }

    Only REVIEWER and ADMIN roles may call this endpoint.
    Original AI content is preserved; reviewer_note stores the change reason.
    """
    permission_classes = [IsAuthenticated, CanReview]

    def post(self, request, analysis_id, pk):
        analysis = get_object_or_404(CaseAnalysis, id=analysis_id)
        finding  = get_object_or_404(AnalysisFinding, id=pk, analysis=analysis)

        new_status = request.data.get("review_status", "").upper()
        note       = request.data.get("reviewer_note", "")

        valid = [r[0] for r in AnalysisFinding.REVIEW_CHOICES]
        if new_status not in valid:
            return Response(
                {"error": f"Invalid review_status. Choices: {valid}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        finding.review_status = new_status
        finding.reviewer_note = note
        finding.save(update_fields=["review_status", "reviewer_note"])

        return Response(AnalysisFindingSerializer(finding).data)


class AnalysisLatestView(APIView):
    """
    GET /api/analysis/latest/?case=<uuid>
    Convenience: returns the most recent COMPLETED analysis for a case.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        case_id = request.query_params.get("case")
        if not case_id:
            return Response(
                {"error": "case query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        analysis = (
            CaseAnalysis.objects
            .filter(accessible_cases_filter(request.user),
                    case_id=case_id, status=AnalysisStatus.COMPLETED)
            .order_by("-version")
            .first()
        )
        if not analysis:
            return Response(
                {"message": "No completed analysis found for this case."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(
            CaseAnalysisDetailSerializer(analysis, context={"request": request}).data
        )


class AnalysisDiffView(APIView):
    """
    GET /api/analysis/<analysis_id>/diff/?against=<other_analysis_id>

    Compares two analysis versions of the same case: finding counts per
    type, findings present in only one version (matched on normalised
    heading + type), retrieved sections added or dropped, and a line diff
    of the executive summary. Without `against`, compares with the
    previous version.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, analysis_id):
        import difflib
        from collections import Counter

        allowed = CaseAnalysis.objects.filter(accessible_cases_filter(request.user))
        new = get_object_or_404(allowed, id=analysis_id)
        other_id = request.query_params.get("against")
        if other_id:
            old = get_object_or_404(allowed, id=other_id, case=new.case)
        else:
            old = (allowed.filter(case=new.case, version__lt=new.version)
                   .order_by("-version").first())
            if old is None:
                return Response({"error": "No earlier version to compare with."},
                                status=status.HTTP_404_NOT_FOUND)

        def key(f):
            return (f.finding_type, " ".join((f.heading or f.content[:80]).lower().split()))

        old_f = {key(f): f for f in old.findings.all()}
        new_f = {key(f): f for f in new.findings.all()}
        old_counts = Counter(f.finding_type for f in old_f.values())
        new_counts = Counter(f.finding_type for f in new_f.values())

        def brief(f):
            return {"finding_type": f.finding_type, "heading": f.heading,
                    "review_status": f.review_status}

        old_refs = {s.get("reference") for s in (old.retrieval_sources or [])}
        new_refs = {s.get("reference") for s in (new.retrieval_sources or [])}

        return Response({
            "case": str(new.case_id),
            "old": {"id": str(old.id), "version": old.version, "llm_model": old.llm_model,
                    "template_version": old.template_version},
            "new": {"id": str(new.id), "version": new.version, "llm_model": new.llm_model,
                    "template_version": new.template_version},
            "counts": [
                {"finding_type": t, "old": old_counts.get(t, 0), "new": new_counts.get(t, 0)}
                for t in sorted(set(old_counts) | set(new_counts))
            ],
            "only_in_old": [brief(old_f[k]) for k in old_f.keys() - new_f.keys()],
            "only_in_new": [brief(new_f[k]) for k in new_f.keys() - old_f.keys()],
            "unchanged": len(old_f.keys() & new_f.keys()),
            "sections_added": sorted(r for r in new_refs - old_refs if r),
            "sections_dropped": sorted(r for r in old_refs - new_refs if r),
            "summary_diff": list(difflib.unified_diff(
                (old.executive_summary or "").splitlines(),
                (new.executive_summary or "").splitlines(),
                fromfile=f"v{old.version}", tofile=f"v{new.version}", lineterm="", n=0,
            ))[2:],
        })
