"""
reports.views
──────────────
Decision-support report generation, listing, section review,
HTML export, and judicial-decision recording endpoints.
"""

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import CanReview
from apps.cases.models import Case
from apps.cases.permissions import accessible_cases_filter, user_can_access_case
from rest_framework.exceptions import PermissionDenied
from apps.cases.permissions import accessible_cases_filter, user_can_access_case
from rest_framework.exceptions import PermissionDenied
from apps.analysis.models import CaseAnalysis, AnalysisStatus

from .models import DecisionSupportReport, ReportSection, ReportStatus, SectionStatus
from .serializers import (
    GenerateReportSerializer,
    RecordJudicialDecisionSerializer,
    ReportDetailSerializer,
    ReportListSerializer,
    ReportSectionSerializer,
)


class GenerateReportView(APIView):
    """
    POST /api/reports/generate/
    Body: { "case": "<uuid>", "analysis": "<uuid>" (optional) }

    Generates a new versioned decision-support report from the latest
    (or specified) CaseAnalysis.
    """
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = GenerateReportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        case_id     = serializer.validated_data["case"]
        analysis_id = serializer.validated_data.get("analysis")

        case = get_object_or_404(Case, id=case_id)
        if not user_can_access_case(request.user, case):
            raise PermissionDenied("You do not have permission to access this case.")

        # Resolve analysis
        if analysis_id:
            analysis = get_object_or_404(
                CaseAnalysis, id=analysis_id, case=case,
                status=AnalysisStatus.COMPLETED,
            )
        else:
            analysis = (
                CaseAnalysis.objects
                .filter(case=case, status=AnalysisStatus.COMPLETED)
                .order_by("-version")
                .first()
            )
            if not analysis:
                return Response(
                    {"error": (
                        "No completed analysis found for this case. "
                        "Run POST /api/analysis/run/ first."
                    )},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        from .services import generate_report
        report = generate_report(case=case, analysis=analysis,
                                  requested_by=request.user)

        return Response(
            ReportDetailSerializer(report, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class ReportListView(generics.ListAPIView):
    """GET /api/reports/?case=<uuid>"""
    serializer_class   = ReportListSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = DecisionSupportReport.objects.select_related("case", "generated_by")
        qs = qs.filter(accessible_cases_filter(self.request.user))
        case_id = self.request.query_params.get("case")
        if case_id:
            qs = qs.filter(case_id=case_id)
        stat = self.request.query_params.get("status")
        if stat:
            qs = qs.filter(status=stat.upper())
        return qs.order_by("-version")


class ReportDetailView(generics.RetrieveAPIView):
    """GET /api/reports/<uuid>/"""
    serializer_class   = ReportDetailSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (DecisionSupportReport.objects.prefetch_related("sections")
                .filter(accessible_cases_filter(self.request.user)))


class ReportSectionReviewView(APIView):
    """
    POST /api/reports/<report_id>/sections/<section_number>/review/
    Body: { "reviewed_content": "...", "reviewer_note": "...",
            "status": "ACCEPTED"|"EDITED"|"REJECTED" }
    Requires CanReview permission.
    """
    permission_classes = [IsAuthenticated, CanReview]

    def post(self, request, report_id, section_number):
        report  = get_object_or_404(DecisionSupportReport, id=report_id)
        section = get_object_or_404(ReportSection, report=report,
                                    section_number=section_number)

        new_status       = request.data.get("status", SectionStatus.ACCEPTED).upper()
        reviewed_content = request.data.get("reviewed_content", "").strip()
        note             = request.data.get("reviewer_note", "")

        valid_statuses = [s[0] for s in SectionStatus.choices]
        if new_status not in valid_statuses:
            return Response(
                {"error": f"Invalid status. Choices: {valid_statuses}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # original_content is never modified — only reviewed_content changes
        section.reviewed_content = reviewed_content
        section.reviewer_note    = note
        section.status           = new_status
        section.reviewed_by      = request.user
        section.reviewed_at      = timezone.now()
        section.save(update_fields=[
            "reviewed_content", "reviewer_note", "status",
            "reviewed_by", "reviewed_at",
        ])

        # If all sections reviewed, mark report as REVIEWED
        pending = report.sections.filter(status=SectionStatus.PENDING).count()
        if pending == 0 and report.status == ReportStatus.DRAFT:
            report.status      = ReportStatus.REVIEWED
            report.reviewed_by = request.user
            report.reviewed_at = timezone.now()
            report.save(update_fields=["status", "reviewed_by", "reviewed_at"])

        return Response(ReportSectionSerializer(section).data)


class FinaliseReportView(APIView):
    """
    POST /api/reports/<report_id>/finalise/
    Marks a REVIEWED report as FINALISED.
    Requires CanReview permission.
    """
    permission_classes = [IsAuthenticated, CanReview]

    def post(self, request, report_id):
        report = get_object_or_404(DecisionSupportReport, id=report_id)

        if report.status not in (ReportStatus.DRAFT, ReportStatus.REVIEWED):
            return Response(
                {"error": f"Report is {report.get_status_display()} — cannot finalise."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        report.status      = ReportStatus.FINALISED
        report.reviewed_by = request.user
        report.reviewed_at = timezone.now()
        report.save(update_fields=["status", "reviewed_by", "reviewed_at"])

        return Response(ReportDetailSerializer(report).data)


class RecordJudicialDecisionView(APIView):
    """
    POST /api/reports/<report_id>/judicial-decision/

    Records the ACTUAL court decision for a report.
    Requires CanReview. Requires an explicit confirmation string to
    prevent accidental misuse.

    The judicial decision is COMPLETELY SEPARATE from the AI report.
    """
    permission_classes = [IsAuthenticated, CanReview]

    def post(self, request, report_id):
        report     = get_object_or_404(DecisionSupportReport, id=report_id)
        serializer = RecordJudicialDecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        report.judicial_decision              = serializer.validated_data["judicial_decision"]
        report.judicial_decision_recorded_by  = request.user
        report.judicial_decision_recorded_at  = timezone.now()
        report.save(update_fields=[
            "judicial_decision",
            "judicial_decision_recorded_by",
            "judicial_decision_recorded_at",
        ])

        return Response({
            "message":            "Judicial decision recorded.",
            "report_id":          str(report.id),
            "recorded_at":        str(report.judicial_decision_recorded_at),
            "recorded_by":        request.user.username,
            "separation_notice":  (
                "The judicial decision is stored SEPARATELY from the AI-generated "
                "report content. It records what the court actually decided."
            ),
        })


class ReportHTMLExportView(APIView):
    """
    GET /api/reports/<report_id>/export/html/
    Returns a standalone HTML document of the report suitable for printing.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, report_id):
        report = get_object_or_404(
            DecisionSupportReport.objects.prefetch_related("sections__reviewed_by")
            .filter(accessible_cases_filter(request.user)),
            id=report_id,
        )
        from .services import render_report_html
        html = render_report_html(report, lang=request.query_params.get("lang", "both"))
        from django.http import HttpResponse
        return HttpResponse(html, content_type="text/html; charset=utf-8")


class ReportPDFExportView(APIView):
    """
    GET /api/reports/<report_id>/export/pdf/
    Returns the report as a PDF download.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, report_id):
        report = get_object_or_404(
            DecisionSupportReport.objects.select_related("case", "reviewed_by")
            .filter(accessible_cases_filter(request.user)),
            id=report_id,
        )
        from django.http import HttpResponse
        from .pdf import render_report_pdf
        lang = request.query_params.get("lang", "both")  # cited-provisions language: en | hi | both
        pdf = render_report_pdf(report, lang=lang)
        name = f"report_{report.case.case_number}_v{report.version}".replace("/", "-")
        resp = HttpResponse(pdf, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{name}.pdf"'
        return resp


class ReportDiffView(APIView):
    """
    GET /api/reports/<report_id>/diff/?against=<other_report_id>

    Section-by-section comparison of two report versions of the same case.
    Without `against`, compares with the previous version. Uses the text a
    reader sees (reviewed content if present, else the AI original).
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, report_id):
        import difflib
        allowed = DecisionSupportReport.objects.filter(accessible_cases_filter(request.user))
        new = get_object_or_404(allowed, id=report_id)
        other_id = request.query_params.get("against")
        if other_id:
            old = get_object_or_404(allowed, id=other_id, case=new.case)
        else:
            old = (allowed.filter(case=new.case, version__lt=new.version)
                   .order_by("-version").first())
            if old is None:
                return Response({"error": "No earlier version to compare with."},
                                status=status.HTTP_404_NOT_FOUND)

        old_secs = {s.section_number: s for s in old.sections.all()}
        new_secs = {s.section_number: s for s in new.sections.all()}
        sections = []
        for num in sorted(set(old_secs) | set(new_secs)):
            a, b = old_secs.get(num), new_secs.get(num)
            a_txt = a.active_content if a else ""
            b_txt = b.active_content if b else ""
            diff = list(difflib.unified_diff(
                a_txt.splitlines(), b_txt.splitlines(),
                fromfile=f"v{old.version}", tofile=f"v{new.version}", lineterm="", n=1,
            ))
            sections.append({
                "section_number": num,
                "section_title": (b or a).section_title,
                "changed": a_txt != b_txt,
                "old_status": a.status if a else None,
                "new_status": b.status if b else None,
                "similarity": round(difflib.SequenceMatcher(None, a_txt, b_txt).ratio(), 3),
                "diff": diff[2:] if len(diff) > 2 else [],
            })
        return Response({
            "case": str(new.case_id),
            "old": {"id": str(old.id), "version": old.version, "status": old.status},
            "new": {"id": str(new.id), "version": new.version, "status": new.status},
            "changed_sections": sum(1 for s in sections if s["changed"]),
            "sections": sections,
        })


class LatestReportView(APIView):
    """
    GET /api/reports/latest/?case=<uuid>
    Returns the most recent report for a case.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        case_id = request.query_params.get("case")
        if not case_id:
            return Response(
                {"error": "case query parameter is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        report = (
            DecisionSupportReport.objects
            .filter(accessible_cases_filter(request.user), case_id=case_id)
            .order_by("-version")
            .first()
        )
        if not report:
            return Response(
                {"message": "No report found for this case."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(
            ReportDetailSerializer(report, context={"request": request}).data
        )
