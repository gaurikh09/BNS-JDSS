"""
submissions.views
──────────────────
Petition filing, claim extraction, legal citation verification,
contradiction detection, and disputed-issues update endpoints.
"""

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import CanReview
from apps.cases.models import Case

from .models import (
    Claim, ContradictionFlag, ContradictionStatus,
    LegalCitation, Submission, SubmissionParty,
)
from .serializers import (
    ClaimCreateSerializer, ClaimSerializer,
    ContradictionFlagSerializer,
    LegalCitationSerializer,
    SubmissionCreateSerializer,
    SubmissionDetailSerializer,
    SubmissionListSerializer,
)


# ── Submission CRUD ────────────────────────────────────────────────────

class SubmissionListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/submissions/?case=<uuid>&party=PROSECUTION
    POST /api/submissions/
    """
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        return SubmissionCreateSerializer if self.request.method == "POST" else SubmissionListSerializer

    def get_queryset(self):
        qs = Submission.objects.select_related("case", "filed_by")
        case_id = self.request.query_params.get("case")
        if case_id:
            qs = qs.filter(case_id=case_id)
        else:
            qs = qs.filter(case__created_by=self.request.user)
        party = self.request.query_params.get("party")
        if party:
            qs = qs.filter(party=party.upper())
        stype = self.request.query_params.get("type")
        if stype:
            qs = qs.filter(submission_type=stype.upper())
        return qs.order_by("filed_date", "party")

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        submission = serializer.save(filed_by=request.user)

        # Trigger analysis pipeline asynchronously
        # (synchronous in Phase 4; Celery in later phases)
        try:
            from .services import analyse_submission
            analyse_submission(submission)
        except Exception as exc:
            # Analysis failure must not block the submission being saved
            import logging
            logging.getLogger(__name__).warning(
                "Submission analysis failed for %s: %s", submission.id, exc
            )

        detail = SubmissionDetailSerializer(submission, context={"request": request})
        return Response(detail.data, status=status.HTTP_201_CREATED)


class SubmissionDetailView(generics.RetrieveUpdateAPIView):
    """
    GET   /api/submissions/<uuid>/
    PATCH /api/submissions/<uuid>/
    """
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        if self.request.method in ("PUT", "PATCH"):
            return SubmissionCreateSerializer
        return SubmissionDetailSerializer

    def get_queryset(self):
        return Submission.objects.select_related("case", "filed_by") \
            .prefetch_related("claims__citations", "citations")


# ── Re-analyse an existing submission ─────────────────────────────────

class ReanalyseSubmissionView(APIView):
    """
    POST /api/submissions/<uuid>/analyse/
    Re-runs claim extraction and citation verification on an existing
    submission. Useful after the legal knowledge base is updated.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        submission = get_object_or_404(Submission, id=pk)
        from .services import analyse_submission
        try:
            result = analyse_submission(submission, force=True)
            return Response({
                "message":        "Analysis complete.",
                "claims_found":   result.get("claims_found", 0),
                "citations_found": result.get("citations_found", 0),
                "contradictions_found": result.get("contradictions_found", 0),
            })
        except Exception as exc:
            return Response(
                {"error": f"Analysis failed: {exc}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


# ── Claims ─────────────────────────────────────────────────────────────

class ClaimListView(generics.ListAPIView):
    """GET /api/submissions/<submission_id>/claims/"""
    serializer_class   = ClaimSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        sub = get_object_or_404(Submission, id=self.kwargs["submission_id"])
        qs = Claim.objects.filter(submission=sub).prefetch_related("citations")
        ctype = self.request.query_params.get("type")
        if ctype:
            qs = qs.filter(claim_type=ctype.upper())
        return qs.order_by("claim_type")


class ClaimDetailView(generics.RetrieveUpdateAPIView):
    """
    GET   /api/submissions/<submission_id>/claims/<uuid>/
    PATCH /api/submissions/<submission_id>/claims/<uuid>/
          (reviewer: can set human_verified=True, correct claim_text)
    """
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        # Use write serializer for mutations; full read serializer for GET
        if self.request.method in ("PUT", "PATCH"):
            return ClaimCreateSerializer
        return ClaimSerializer

    def get_queryset(self):
        return Claim.objects.filter(submission_id=self.kwargs["submission_id"])

    def update(self, request, *args, **kwargs):
        """Return the full ClaimSerializer representation after update."""
        kwargs["partial"] = True
        instance = self.get_object()
        write_serializer = ClaimCreateSerializer(
            instance, data=request.data, partial=True
        )
        write_serializer.is_valid(raise_exception=True)
        claim = write_serializer.save()
        read_serializer = ClaimSerializer(claim, context={"request": request})
        return Response(read_serializer.data)


# ── Citations ──────────────────────────────────────────────────────────

class CitationListView(generics.ListAPIView):
    """GET /api/submissions/<submission_id>/citations/"""
    serializer_class   = LegalCitationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        sub = get_object_or_404(Submission, id=self.kwargs["submission_id"])
        return LegalCitation.objects.filter(submission=sub).select_related("verified_section")


# ── Contradiction flags ────────────────────────────────────────────────

class ContradictionListView(generics.ListAPIView):
    """
    GET /api/submissions/contradictions/?case=<uuid>
    Lists contradiction flags for a case, optionally filtered by status.
    """
    serializer_class   = ContradictionFlagSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = ContradictionFlag.objects.select_related(
            "claim_a__submission", "claim_b__submission", "resolved_by"
        )
        case_id = self.request.query_params.get("case")
        if case_id:
            qs = qs.filter(case_id=case_id)
        stat = self.request.query_params.get("status")
        if stat:
            qs = qs.filter(status=stat.upper())
        return qs.order_by("-detected_at")


class ResolveContradictionView(APIView):
    """
    POST /api/submissions/contradictions/<uuid>/resolve/
    Authorised reviewer resolves a contradiction flag.
    """
    permission_classes = [IsAuthenticated, CanReview]

    def post(self, request, pk):
        flag = get_object_or_404(ContradictionFlag, id=pk)
        new_status = request.data.get("status", ContradictionStatus.RESOLVED)
        note       = request.data.get("resolution_note", "")

        valid = [s[0] for s in ContradictionStatus.choices]
        if new_status not in valid:
            return Response(
                {"error": f"Invalid status. Choices: {valid}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        flag.status          = new_status
        flag.resolution_note = note
        flag.resolved_by     = request.user
        flag.resolved_at     = timezone.now()
        flag.save(update_fields=["status", "resolution_note", "resolved_by", "resolved_at"])

        return Response(ContradictionFlagSerializer(flag).data)


# ── Comparison view ────────────────────────────────────────────────────

class SubmissionComparisonView(APIView):
    """
    GET /api/submissions/compare/?case=<uuid>

    Returns prosecution and defence submissions side-by-side with their
    claims, citations, and any contradiction flags — for the disputed-
    issues comparison page.  Both sides receive equal depth of analysis.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        case_id = request.query_params.get("case")
        if not case_id:
            return Response({"error": "case query parameter is required."},
                            status=status.HTTP_400_BAD_REQUEST)

        case = get_object_or_404(Case, id=case_id)

        def get_submissions(party):
            subs = Submission.objects.filter(
                case=case, party=party
            ).prefetch_related("claims__citations", "citations").order_by("filed_date")
            return SubmissionDetailSerializer(subs, many=True,
                                              context={"request": request}).data

        contradictions = ContradictionFlag.objects.filter(
            case=case
        ).select_related("claim_a__submission", "claim_b__submission")

        return Response({
            "case_id":      str(case.id),
            "case_number":  case.case_number,
            "prosecution":  get_submissions(SubmissionParty.PROSECUTION),
            "defence":      get_submissions(SubmissionParty.DEFENCE),
            "contradictions": ContradictionFlagSerializer(
                contradictions, many=True
            ).data,
            "note": (
                "Both prosecution and defence submissions receive symmetrical "
                "analysis depth. Contradiction flags are AI-generated and "
                "require human review before being treated as findings."
            ),
        })
