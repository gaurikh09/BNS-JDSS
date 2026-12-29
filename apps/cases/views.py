"""
cases.views
────────────
Case registration and case management API views.
"""

from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.models import UserRole

from .models import Case, CaseParty, DisputedIssue, ProceduralEvent
from .permissions import CanAccessCase, CanModifyCase
from .serializers import (
    CaseCreateSerializer,
    CaseDetailSerializer,
    CaseListSerializer,
    CasePartySerializer,
    DisputedIssueSerializer,
    ProceduralEventSerializer,
)


class CaseListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/cases/  – list accessible cases
    POST /api/cases/  – register a new case
    """

    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return CaseCreateSerializer
        return CaseListSerializer

    def get_queryset(self):
        # Admins and reviewers see all cases; others see cases they created,
        # are assigned to as counsel, or filed a document/submission in.
        from .permissions import accessible_cases_filter
        return Case.objects.filter(accessible_cases_filter(self.request.user, prefix=""))

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        case = serializer.save(created_by=request.user)
        # Return full detail on creation
        detail = CaseDetailSerializer(case, context={"request": request})
        return Response(detail.data, status=status.HTTP_201_CREATED)


class CaseDetailView(generics.RetrieveUpdateAPIView):
    """
    GET   /api/cases/{id}/  – full case detail
    PATCH /api/cases/{id}/  – update case (admin only for stage/metadata changes)
    """

    queryset = Case.objects.all()
    permission_classes = [IsAuthenticated, CanAccessCase]
    lookup_field = "id"

    def get_serializer_class(self):
        if self.request.method in ("PUT", "PATCH"):
            return CaseCreateSerializer
        return CaseDetailSerializer


# ── Case sub-resources ────────────────────────────────────────────────

class CasePartyListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/cases/{case_id}/parties/  – list parties
    POST /api/cases/{case_id}/parties/  – add a party
    """

    serializer_class = CasePartySerializer
    permission_classes = [IsAuthenticated]

    def get_case(self):
        return get_object_or_404(Case, id=self.kwargs["case_id"])

    def get_queryset(self):
        return CaseParty.objects.filter(case=self.get_case())

    def perform_create(self, serializer):
        serializer.save(case=self.get_case())


class ProceduralEventListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/cases/{case_id}/events/  – list procedural events
    POST /api/cases/{case_id}/events/  – record a new event
    """

    serializer_class = ProceduralEventSerializer
    permission_classes = [IsAuthenticated]

    def get_case(self):
        return get_object_or_404(Case, id=self.kwargs["case_id"])

    def get_queryset(self):
        return ProceduralEvent.objects.filter(case=self.get_case()).order_by("event_date")

    def perform_create(self, serializer):
        event = serializer.save(case=self.get_case(), recorded_by=self.request.user)
        # If the event changes the case stage, update it
        if event.stage_after:
            case = self.get_case()
            case.stage = event.stage_after
            case.save(update_fields=["stage", "updated_at"])


class DisputedIssueListCreateView(generics.ListCreateAPIView):
    """
    GET  /api/cases/{case_id}/issues/  – list disputed issues
    POST /api/cases/{case_id}/issues/  – add a disputed issue
    """

    serializer_class = DisputedIssueSerializer
    permission_classes = [IsAuthenticated]

    def get_case(self):
        return get_object_or_404(Case, id=self.kwargs["case_id"])

    def get_queryset(self):
        return DisputedIssue.objects.filter(case=self.get_case())

    def perform_create(self, serializer):
        serializer.save(case=self.get_case())


class CaseCounselView(generics.GenericAPIView):
    """
    GET    /api/cases/{id}/counsel/                     – list assigned counsel
    POST   /api/cases/{id}/counsel/  {"username": ...}  – assign a user as counsel
    DELETE /api/cases/{id}/counsel/  {"username": ...}  – remove
    Only the case creator or an admin may change the list. Only PROSECUTION
    and DEFENCE accounts can be counsel.
    """
    permission_classes = [IsAuthenticated]

    def _case(self, request, case_id, write=False):
        from rest_framework.exceptions import PermissionDenied
        from .permissions import user_can_access_case
        case = get_object_or_404(Case, id=case_id)
        if not user_can_access_case(request.user, case):
            raise PermissionDenied("You do not have permission to access this case.")
        if write and not (request.user.role == UserRole.ADMIN or case.created_by_id == request.user.id):
            raise PermissionDenied("Only the case creator or an admin can assign counsel.")
        return case

    @staticmethod
    def _payload(case):
        return {"case": str(case.id), "counsel": [
            {"id": u.id, "username": u.username, "role": u.role}
            for u in case.counsel.order_by("username")]}

    def get(self, request, case_id):
        return Response(self._payload(self._case(request, case_id)))

    def post(self, request, case_id):
        from apps.accounts.models import User
        case = self._case(request, case_id, write=True)
        username = str(request.data.get("username", "")).strip()
        user = User.objects.filter(username=username, is_active=True).first()
        if user is None:
            return Response({"error": f"No active user '{username}'."}, status=status.HTTP_400_BAD_REQUEST)
        if user.role not in (UserRole.PROSECUTION, UserRole.DEFENCE):
            return Response({"error": "Only prosecution or defence accounts can be counsel."},
                            status=status.HTTP_400_BAD_REQUEST)
        case.counsel.add(user)
        return Response(self._payload(case))

    def delete(self, request, case_id):
        case = self._case(request, case_id, write=True)
        username = str(request.data.get("username", "")).strip()
        case.counsel.remove(*case.counsel.filter(username=username))
        return Response(self._payload(case))


# ── Case insights: similar cases and timeline ───────────────────────

def _viewable_case_or_404(request, case_id):
    """The case if the user may view it; 404 otherwise, so a case the user
    cannot see is indistinguishable from one that does not exist."""
    from django.http import Http404
    from .permissions import user_can_access_case
    case = Case.objects.filter(id=case_id).first()
    if case is None or not user_can_access_case(request.user, case):
        raise Http404("Case not found.")
    return case


class CaseSimilarView(generics.GenericAPIView):
    """
    GET /api/cases/{id}/similar/?top_k=5  – cases with similar facts that the
    requesting user is allowed to view, with the sections cited in them.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, case_id):
        from .similar import DEFAULT_TOP_K, similar_payload
        case = _viewable_case_or_404(request, case_id)
        try:
            top_k = max(1, min(int(request.query_params.get("top_k", DEFAULT_TOP_K)), 20))
        except ValueError:
            top_k = DEFAULT_TOP_K
        return Response(similar_payload(case, request.user, top_k=top_k))


class CaseTimelineView(generics.GenericAPIView):
    """
    GET /api/cases/{id}/timeline/  – dated items and claim contradiction links.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, case_id):
        from .timeline import build_timeline
        case = _viewable_case_or_404(request, case_id)
        return Response(build_timeline(case))
