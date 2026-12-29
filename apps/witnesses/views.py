"""
witnesses.views
────────────────
Witness profile CRUD, statement versioning, inconsistency detection,
and reviewer resolution endpoints.
"""

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import CanReview
from apps.cases.models import Case

from .models import InconsistencyResolution, StatementInconsistency, Witness, WitnessStatement
from .serializers import (
    StatementInconsistencySerializer,
    WitnessCreateSerializer,
    WitnessDetailSerializer,
    WitnessListSerializer,
    WitnessStatementSerializer,
)


# ── Witness CRUD ───────────────────────────────────────────────────────

class WitnessListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/witnesses/?case=<uuid>
    POST /api/witnesses/
    """
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        return WitnessCreateSerializer if self.request.method == "POST" else WitnessListSerializer

    def get_queryset(self):
        qs = Witness.objects.select_related("case", "registered_by")
        case_id = self.request.query_params.get("case")
        if case_id:
            qs = qs.filter(case_id=case_id)
        else:
            qs = qs.filter(case__created_by=self.request.user)
        role = self.request.query_params.get("role")
        if role:
            qs = qs.filter(role=role.upper())
        party = self.request.query_params.get("party")
        if party:
            qs = qs.filter(party_alignment=party.upper())
        return qs

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        witness = serializer.save(registered_by=request.user)
        detail  = WitnessDetailSerializer(witness, context={"request": request})
        return Response(detail.data, status=status.HTTP_201_CREATED)


class WitnessDetailView(generics.RetrieveUpdateAPIView):
    """
    GET   /api/witnesses/<uuid>/
    PATCH /api/witnesses/<uuid>/
    """
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        return WitnessCreateSerializer if self.request.method in ("PUT", "PATCH") else WitnessDetailSerializer

    def get_queryset(self):
        return Witness.objects.select_related("case", "registered_by")


# ── Statements ─────────────────────────────────────────────────────────

class StatementListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/witnesses/<witness_id>/statements/
    POST /api/witnesses/<witness_id>/statements/
    """
    serializer_class   = WitnessStatementSerializer
    permission_classes = [IsAuthenticated]

    def _get_witness(self):
        return get_object_or_404(Witness, id=self.kwargs["witness_id"])

    def get_queryset(self):
        return WitnessStatement.objects.filter(
            witness=self._get_witness()
        ).select_related("source_document", "entered_by").order_by("examination_type", "version_number")

    def perform_create(self, serializer):
        serializer.save(
            witness    = self._get_witness(),
            entered_by = self.request.user,
        )


class StatementDetailView(generics.RetrieveUpdateAPIView):
    """
    GET   /api/witnesses/<witness_id>/statements/<uuid>/
    PATCH /api/witnesses/<witness_id>/statements/<uuid>/   (court_finding by reviewer only)
    """
    serializer_class   = WitnessStatementSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return WitnessStatement.objects.filter(witness_id=self.kwargs["witness_id"])


# ── Inconsistency detection ────────────────────────────────────────────

class DetectInconsistenciesView(APIView):
    """
    POST /api/witnesses/<witness_id>/detect-inconsistencies/

    Compares all pairs of statements for a witness and flags differences.
    Uses the diff-based inconsistency detector in ai/extraction/.

    The AI flags inconsistencies for human review — it does NOT determine
    whether they are material or reflect on credibility.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, witness_id):
        witness    = get_object_or_404(Witness, id=witness_id)
        statements = list(WitnessStatement.objects.filter(witness=witness).order_by("created_at"))

        if len(statements) < 2:
            return Response(
                {"message": "At least two statements are needed to detect inconsistencies.",
                 "inconsistencies_found": 0},
                status=status.HTTP_200_OK,
            )

        from ai.extraction.inconsistency_detector import detect_inconsistencies

        new_count  = 0
        pairs_checked = 0

        # Compare all ordered pairs (A, B) where A was created before B
        for i in range(len(statements)):
            for j in range(i + 1, len(statements)):
                stmt_a = statements[i]
                stmt_b = statements[j]
                pairs_checked += 1

                findings = detect_inconsistencies(stmt_a.statement_text, stmt_b.statement_text)

                for finding in findings:
                    # Avoid re-creating exact duplicates
                    exists = StatementInconsistency.objects.filter(
                        witness=witness,
                        statement_a=stmt_a,
                        statement_b=stmt_b,
                        passage_a=finding["passage_a"],
                        passage_b=finding["passage_b"],
                    ).exists()

                    if not exists:
                        StatementInconsistency.objects.create(
                            witness        = witness,
                            statement_a    = stmt_a,
                            statement_b    = stmt_b,
                            passage_a      = finding["passage_a"],
                            passage_b      = finding["passage_b"],
                            ai_explanation = finding["explanation"],
                            ai_model       = finding.get("model", "diff_detector"),
                            severity_hint  = finding.get("severity", "MEDIUM"),
                        )
                        new_count += 1

        total = StatementInconsistency.objects.filter(witness=witness).count()
        return Response({
            "witness_id":         str(witness.id),
            "pairs_checked":      pairs_checked,
            "new_inconsistencies": new_count,
            "total_inconsistencies": total,
            "note": (
                "These flags are AI-generated and require human review. "
                "They are NOT findings of fact or credibility determinations."
            ),
        })


class InconsistencyListView(generics.ListAPIView):
    """
    GET /api/witnesses/<witness_id>/inconsistencies/
    """
    serializer_class   = StatementInconsistencySerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        witness = get_object_or_404(Witness, id=self.kwargs["witness_id"])
        qs = StatementInconsistency.objects.filter(witness=witness)
        resolution = self.request.query_params.get("resolution")
        if resolution:
            qs = qs.filter(resolution=resolution.upper())
        return qs.order_by("-detected_at")


class ResolveInconsistencyView(APIView):
    """
    POST /api/witnesses/inconsistencies/<uuid>/resolve/
    Authorised reviewer records a resolution for a flagged inconsistency.
    """
    permission_classes = [IsAuthenticated, CanReview]

    def post(self, request, pk):
        inc = get_object_or_404(StatementInconsistency, id=pk)

        resolution = request.data.get("resolution", "").upper()
        note       = request.data.get("resolution_note", "")

        valid = [r[0] for r in InconsistencyResolution.choices]
        if resolution not in valid:
            return Response(
                {"error": f"Invalid resolution. Choices: {valid}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        inc.resolution      = resolution
        inc.resolution_note = note
        inc.resolved_by     = request.user
        inc.resolved_at     = timezone.now()
        inc.save(update_fields=["resolution", "resolution_note", "resolved_by", "resolved_at"])

        return Response(StatementInconsistencySerializer(inc).data)
