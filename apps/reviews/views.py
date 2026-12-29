"""
reviews.views
──────────────
Review session management and per-finding review action endpoints.
"""

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import CanReview
from apps.analysis.models import AnalysisFinding
from apps.cases.models import Case
from apps.reports.models import ReportSection

from .models import ReviewFinding, ReviewSession, SessionStatus
from .serializers import (
    ReviewFindingCreateSerializer,
    ReviewFindingSerializer,
    ReviewSessionSerializer,
    StartSessionSerializer,
)


class StartSessionView(APIView):
    """
    POST /api/reviews/sessions/
    Start a new review session for a case (optionally linked to an analysis or report).
    Requires CanReview permission.
    """
    permission_classes = [IsAuthenticated, CanReview]

    def post(self, request):
        serializer = StartSessionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        case = get_object_or_404(Case, id=serializer.validated_data["case"])

        from apps.analysis.models import CaseAnalysis
        from apps.reports.models import DecisionSupportReport

        analysis = None
        if serializer.validated_data.get("analysis"):
            analysis = get_object_or_404(
                CaseAnalysis,
                id=serializer.validated_data["analysis"],
                case=case,
            )

        report = None
        if serializer.validated_data.get("report"):
            report = get_object_or_404(
                DecisionSupportReport,
                id=serializer.validated_data["report"],
                case=case,
            )

        session = ReviewSession.objects.create(
            case     = case,
            analysis = analysis,
            report   = report,
            reviewer = request.user,
        )
        return Response(
            ReviewSessionSerializer(session).data,
            status=status.HTTP_201_CREATED,
        )


class SessionListView(generics.ListAPIView):
    """GET /api/reviews/sessions/?case=<uuid>"""
    serializer_class   = ReviewSessionSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = ReviewSession.objects.select_related("reviewer", "case")
        case_id = self.request.query_params.get("case")
        if case_id:
            qs = qs.filter(case_id=case_id)
        else:
            qs = qs.filter(reviewer=self.request.user)
        return qs.order_by("-started_at")


class SessionDetailView(generics.RetrieveAPIView):
    """GET /api/reviews/sessions/<uuid>/"""
    queryset           = ReviewSession.objects.prefetch_related("findings")
    serializer_class   = ReviewSessionSerializer
    permission_classes = [IsAuthenticated]


class AddReviewActionView(APIView):
    """
    POST /api/reviews/sessions/<uuid>/actions/
    Record a single reviewer action (accept/reject/edit/flag) on a finding or section.

    The original AI text is captured in original_text and never overwritten.
    """
    permission_classes = [IsAuthenticated, CanReview]

    def post(self, request, session_id):
        session = get_object_or_404(ReviewSession, id=session_id)

        if session.status == SessionStatus.COMPLETED:
            return Response(
                {"error": "This session is already completed."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = ReviewFindingCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Populate original_text from the target if not provided in the request
        data = serializer.validated_data
        if not data.get("original_text"):
            target = data.get("analysis_finding") or data.get("report_section")
            if hasattr(target, "content"):
                data["original_text"] = target.content
            elif hasattr(target, "original_content"):
                data["original_text"] = target.original_content

        finding = ReviewFinding.objects.create(
            session          = session,
            analysis_finding = data.get("analysis_finding"),
            report_section   = data.get("report_section"),
            action           = data["action"],
            original_text    = data.get("original_text", ""),
            revised_text     = data.get("revised_text", ""),
            reason           = data.get("reason", ""),
            reviewed_by       = request.user,
        )

        # Update the target's review status
        af = data.get("analysis_finding")
        rs = data.get("report_section")
        if af:
            action_map = {
                "ACCEPT": "ACCEPTED", "REJECT": "REJECTED", "EDIT": "EDITED",
                "FLAG_HALLUCINATION": "FLAGGED_HALLUCINATION",
                "MARK_UNCERTAIN": "MARKED_UNCERTAIN",
            }
            af.review_status = action_map.get(data["action"], "PENDING")
            if data["action"] == "EDIT" and data.get("revised_text"):
                af.reviewer_note = data.get("reason", "")
            af.save(update_fields=["review_status", "reviewer_note"])

        if rs:
            sec_map = {
                "ACCEPT": "ACCEPTED", "REJECT": "REJECTED",
                "EDIT": "EDITED", "FLAG_HALLUCINATION": "REJECTED",
                "MARK_UNCERTAIN": "PENDING",
            }
            rs.status = sec_map.get(data["action"], "PENDING")
            if data["action"] == "EDIT" and data.get("revised_text"):
                rs.reviewed_content = data["revised_text"]
            rs.reviewer_note = data.get("reason", "")
            rs.reviewed_by   = request.user
            rs.reviewed_at   = timezone.now()
            rs.save(update_fields=[
                "status", "reviewed_content",
                "reviewer_note", "reviewed_by", "reviewed_at",
            ])

        return Response(
            ReviewFindingSerializer(finding).data,
            status=status.HTTP_201_CREATED,
        )


class CompleteSessionView(APIView):
    """
    POST /api/reviews/sessions/<uuid>/complete/
    Mark a review session as completed with an optional overall comment.
    """
    permission_classes = [IsAuthenticated, CanReview]

    def post(self, request, session_id):
        session = get_object_or_404(ReviewSession, id=session_id)

        if session.status == SessionStatus.COMPLETED:
            return Response(
                {"error": "Session already completed."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        session.status          = SessionStatus.COMPLETED
        session.overall_comment = request.data.get("overall_comment", "")
        session.completed_at     = timezone.now()
        session.save(update_fields=["status", "overall_comment", "completed_at"])

        return Response(ReviewSessionSerializer(session).data)


class SessionStatsView(APIView):
    """
    GET /api/reviews/sessions/<uuid>/stats/
    Returns aggregate counts for a review session.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, session_id):
        session = get_object_or_404(ReviewSession, id=session_id)
        return Response({
            "session_id":        str(session.id),
            "status":             session.status,
            "total_findings":     session.finding_count,
            "accepted":           session.accepted_count,
            "rejected":           session.rejected_count,
            "hallucinations":      session.hallucination_count,
            "edits":              session.findings.filter(action="EDIT").count(),
            "marked_uncertain":   session.findings.filter(action="MARK_UNCERTAIN").count(),
        })


class ReviewFindingListView(generics.ListAPIView):
    """
    GET /api/reviews/actions/?case=<uuid>&action=FLAG_HALLUCINATION
    List all review actions, optionally filtered.
    """
    serializer_class   = ReviewFindingSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = ReviewFinding.objects.select_related(
            "session", "reviewed_by", "analysis_finding", "report_section"
        )
        case_id = self.request.query_params.get("case")
        if case_id:
            qs = qs.filter(session__case_id=case_id)
        action = self.request.query_params.get("action")
        if action:
            qs = qs.filter(action=action.upper())
        reviewer = self.request.query_params.get("reviewer")
        if reviewer:
            qs = qs.filter(reviewed_by_id=reviewer)
        return qs.order_by("-reviewed_at")
