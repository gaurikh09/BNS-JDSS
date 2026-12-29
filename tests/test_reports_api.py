"""
tests/test_reports_api.py
──────────────────────────
Integration and unit tests for the decision-support report API.

Covers:
- POST /api/reports/generate/  (18 sections created, labels, versioning)
- GET  /api/reports/?case=     (listing, filter)
- GET  /api/reports/<id>/      (detail, disclaimer, top_label, sections)
- POST /api/reports/<id>/sections/<n>/review/  (accept/edit/reject)
- POST /api/reports/<id>/finalise/
- POST /api/reports/<id>/judicial-decision/    (separation from AI content)
- GET  /api/reports/<id>/export/html/
- GET  /api/reports/latest/?case=
- Report generator unit tests (18 sections, Section 18 blank, labels)
- HTML renderer unit tests

Run:
    pytest tests/test_reports_api.py -v
"""

import pytest
from rest_framework import status


# ── Shared fixtures ────────────────────────────────────────────────────

@pytest.fixture
def case_with_analysis(db, prosecution_user, defence_user):
    """Case with KB, submissions, and a completed analysis."""
    from apps.cases.models import Case, CaseStage, CaseCategory
    from apps.legal_sources.models import Act, Section, VerificationStatus
    from apps.submissions.models import Submission, SubmissionParty, SubmissionType
    from apps.analysis.services import run_case_analysis
    from ai.llm.base_adapter import reset_adapter_cache

    case = Case.objects.create(
        case_number="RPT/TEST/001",
        title="Report Test Case — Synthetic",
        category=CaseCategory.NON_BAILABLE,
        stage=CaseStage.CHARGE_FRAMING,
        is_synthetic=True,
        created_by=prosecution_user,
        incident_summary="Alleged theft under BNS s.303.",
        applicable_acts=["BNS"],
    )

    act = Act.objects.create(code="BNS", full_name="Bharatiya Nyaya Sanhita", year=2023)
    Section.objects.create(
        act=act, section_number="303", heading="Theft",
        statutory_text="Whoever intending to take dishonestly commits theft.",
        punishment="Rigorous imprisonment 1-3 years and fine.",
        bailable=False, cognizable=True,
        verification_status=VerificationStatus.EXTRACTED,
        source_url="https://example.com/bns",
    )

    Submission.objects.create(
        case=case, party=SubmissionParty.PROSECUTION,
        submission_type=SubmissionType.WRITTEN_SUBMISSION,
        summary="Accused committed theft under Section 303 BNS.",
        filed_by=prosecution_user,
    )
    Submission.objects.create(
        case=case, party=SubmissionParty.DEFENCE,
        submission_type=SubmissionType.WRITTEN_SUBMISSION,
        summary="Accused disputes identification and the charge.",
        filed_by=defence_user,
    )

    reset_adapter_cache()
    analysis = run_case_analysis(case=case, trigger="MANUAL",
                                  requested_by=prosecution_user)
    reset_adapter_cache()
    return case, analysis


@pytest.fixture
def generated_report(db, case_with_analysis, prosecution_user):
    """A freshly generated DecisionSupportReport."""
    from apps.reports.services import generate_report
    case, analysis = case_with_analysis
    return generate_report(case=case, analysis=analysis, requested_by=prosecution_user)


@pytest.fixture
def first_section(db, generated_report):
    return generated_report.sections.order_by("section_number").first()


# ── Report generation ─────────────────────────────────────────────────

@pytest.mark.django_db
class TestReportGeneration:
    def test_generate_creates_report(self, prosecution_client, case_with_analysis):
        case, analysis = case_with_analysis
        response = prosecution_client.post("/api/reports/generate/", {
            "case":     str(case.id),
            "analysis": str(analysis.id),
        }, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data["status"] == "DRAFT"
        assert data["version"] >= 1

    def test_generate_creates_18_sections(self, prosecution_client, case_with_analysis):
        case, analysis = case_with_analysis
        response = prosecution_client.post("/api/reports/generate/", {
            "case": str(case.id),
        }, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert len(data["sections"]) == 18

    def test_generate_without_analysis_uses_latest(self, prosecution_client,
                                                     case_with_analysis):
        case, _ = case_with_analysis
        response = prosecution_client.post("/api/reports/generate/", {
            "case": str(case.id),
        }, format="json")
        assert response.status_code == status.HTTP_201_CREATED

    def test_generate_fails_without_completed_analysis(self, prosecution_client,
                                                         prosecution_user, db):
        from apps.cases.models import Case, CaseCategory
        bare_case = Case.objects.create(
            case_number="RPT/BARE/001", title="No Analysis Case",
            is_synthetic=True, created_by=prosecution_user,
        )
        response = prosecution_client.post("/api/reports/generate/", {
            "case": str(bare_case.id),
        }, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_generate_unauthenticated_blocked(self, anon_client, case_with_analysis):
        case, _ = case_with_analysis
        response = anon_client.post("/api/reports/generate/", {
            "case": str(case.id),
        }, format="json")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_versions_increment(self, prosecution_client, case_with_analysis):
        case, _ = case_with_analysis
        r1 = prosecution_client.post("/api/reports/generate/",
                                      {"case": str(case.id)}, format="json")
        r2 = prosecution_client.post("/api/reports/generate/",
                                      {"case": str(case.id)}, format="json")
        assert r1.json()["version"] < r2.json()["version"]

    def test_previous_draft_superseded_on_new_generate(self, prosecution_client,
                                                         case_with_analysis):
        case, _ = case_with_analysis
        r1 = prosecution_client.post("/api/reports/generate/",
                                      {"case": str(case.id)}, format="json")
        prosecution_client.post("/api/reports/generate/",
                                 {"case": str(case.id)}, format="json")
        from apps.reports.models import DecisionSupportReport
        old = DecisionSupportReport.objects.get(id=r1.json()["id"])
        assert old.status == "SUPERSEDED"


# ── Report content labels ─────────────────────────────────────────────

@pytest.mark.django_db
class TestReportContentLabels:
    def test_disclaimer_present_in_detail(self, prosecution_client, generated_report):
        response = prosecution_client.get(f"/api/reports/{generated_report.id}/")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "ai_disclaimer" in data
        assert "NOT A JUDICIAL ORDER" in data["ai_disclaimer"]

    def test_top_label_present(self, prosecution_client, generated_report):
        response = prosecution_client.get(f"/api/reports/{generated_report.id}/")
        data = response.json()
        assert "top_label" in data
        assert "AI-GENERATED" in data["top_label"]
        assert "NOT A JUDICIAL ORDER" in data["top_label"]

    def test_every_section_ai_label_present(self, prosecution_client, generated_report):
        response = prosecution_client.get(f"/api/reports/{generated_report.id}/")
        for sec in response.json()["sections"]:
            assert "ai_label" in sec
            assert "AI-GENERATED" in sec["ai_label"]

    def test_all_section_original_content_labelled(self, generated_report):
        """Every section's original_content must contain the AI-generated label."""
        for sec in generated_report.sections.all():
            if sec.section_number == 18:
                # Section 18 is intentionally for reviewer — different label
                assert "HUMAN REVIEWER" in sec.original_content.upper()
            else:
                assert "AI-GENERATED" in sec.original_content, (
                    f"§{sec.section_number} missing AI-GENERATED label."
                )

    def test_section_18_blank_from_generator(self, generated_report):
        """Section 18 must be left for the reviewer — not AI-filled."""
        sec18 = generated_report.sections.get(section_number=18)
        # AI content should explicitly say it's for reviewer, not filled content
        assert "HUMAN REVIEWER" in sec18.original_content.upper()
        assert "AI-GENERATED DECISION SUPPORT" not in sec18.original_content

    def test_judicial_decision_starts_empty(self, generated_report):
        """The judicial decision field must be empty when report is generated."""
        assert generated_report.judicial_decision == ""

    def test_all_18_sections_present(self, generated_report):
        nums = set(generated_report.sections.values_list("section_number", flat=True))
        assert nums == set(range(1, 19)), f"Expected sections 1-18, got: {nums}"


# ── Listing and detail ────────────────────────────────────────────────

@pytest.mark.django_db
class TestReportListing:
    def test_list_by_case(self, prosecution_client, case_with_analysis, generated_report):
        case, _ = case_with_analysis
        response = prosecution_client.get(f"/api/reports/?case={case.id}")
        assert response.status_code == status.HTTP_200_OK
        results = response.json().get("results", response.json())
        ids = [r["id"] for r in (results if isinstance(results, list) else [])]
        assert str(generated_report.id) in ids

    def test_detail_has_sections(self, prosecution_client, generated_report):
        response = prosecution_client.get(f"/api/reports/{generated_report.id}/")
        assert response.status_code == status.HTTP_200_OK
        assert len(response.json()["sections"]) == 18

    def test_latest_returns_report(self, prosecution_client, case_with_analysis,
                                    generated_report):
        case, _ = case_with_analysis
        response = prosecution_client.get(f"/api/reports/latest/?case={case.id}")
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["id"] == str(generated_report.id)

    def test_latest_404_no_report(self, prosecution_client, synthetic_case):
        response = prosecution_client.get(f"/api/reports/latest/?case={synthetic_case.id}")
        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_list_unauthenticated_blocked(self, anon_client, case_with_analysis):
        case, _ = case_with_analysis
        response = anon_client.get(f"/api/reports/?case={case.id}")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


# ── Section review workflow ───────────────────────────────────────────

@pytest.mark.django_db
class TestSectionReview:
    def test_reviewer_can_accept_section(self, reviewer_client, generated_report,
                                          first_section):
        response = reviewer_client.post(
            f"/api/reports/{generated_report.id}/sections/"
            f"{first_section.section_number}/review/",
            {"status": "ACCEPTED", "reviewer_note": "Content verified."},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["status"] == "ACCEPTED"

    def test_reviewer_can_edit_section(self, reviewer_client, generated_report,
                                        first_section):
        response = reviewer_client.post(
            f"/api/reports/{generated_report.id}/sections/"
            f"{first_section.section_number}/review/",
            {
                "status":           "EDITED",
                "reviewed_content": "Corrected content by reviewer.",
                "reviewer_note":    "Minor correction to case number.",
            },
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["status"] == "EDITED"
        assert data["reviewed_content"] == "Corrected content by reviewer."
        # Original content must be preserved
        assert data["original_content"] == first_section.original_content

    def test_original_content_never_modified(self, reviewer_client, generated_report,
                                              first_section):
        original = first_section.original_content
        reviewer_client.post(
            f"/api/reports/{generated_report.id}/sections/"
            f"{first_section.section_number}/review/",
            {"status": "EDITED", "reviewed_content": "Completely new text."},
            format="json",
        )
        first_section.refresh_from_db()
        assert first_section.original_content == original, (
            "original_content must never be modified by reviewer."
        )

    def test_active_content_uses_reviewed_when_present(self, reviewer_client,
                                                         generated_report, first_section):
        reviewer_client.post(
            f"/api/reports/{generated_report.id}/sections/"
            f"{first_section.section_number}/review/",
            {"status": "EDITED", "reviewed_content": "Reviewer's version."},
            format="json",
        )
        first_section.refresh_from_db()
        assert first_section.active_content == "Reviewer's version."

    def test_active_content_uses_original_when_no_review(self, generated_report,
                                                           first_section):
        assert first_section.active_content == first_section.original_content

    def test_non_reviewer_cannot_review_section(self, prosecution_client,
                                                  generated_report, first_section):
        response = prosecution_client.post(
            f"/api/reports/{generated_report.id}/sections/"
            f"{first_section.section_number}/review/",
            {"status": "ACCEPTED"},
            format="json",
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_invalid_section_status_rejected(self, reviewer_client, generated_report,
                                              first_section):
        response = reviewer_client.post(
            f"/api/reports/{generated_report.id}/sections/"
            f"{first_section.section_number}/review/",
            {"status": "NONSENSE"},
            format="json",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_all_sections_reviewed_marks_report_reviewed(self, reviewer_client,
                                                           generated_report):
        for sec in generated_report.sections.all():
            reviewer_client.post(
                f"/api/reports/{generated_report.id}/sections/{sec.section_number}/review/",
                {"status": "ACCEPTED"},
                format="json",
            )
        generated_report.refresh_from_db()
        assert generated_report.status == "REVIEWED"


# ── Finalise ──────────────────────────────────────────────────────────

@pytest.mark.django_db
class TestFinalise:
    def test_reviewer_can_finalise(self, reviewer_client, generated_report):
        response = reviewer_client.post(
            f"/api/reports/{generated_report.id}/finalise/"
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["status"] == "FINALISED"

    def test_non_reviewer_cannot_finalise(self, prosecution_client, generated_report):
        response = prosecution_client.post(
            f"/api/reports/{generated_report.id}/finalise/"
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_finalised_report_cannot_be_finalised_again(self, reviewer_client,
                                                          generated_report):
        reviewer_client.post(f"/api/reports/{generated_report.id}/finalise/")
        response = reviewer_client.post(f"/api/reports/{generated_report.id}/finalise/")
        assert response.status_code == status.HTTP_400_BAD_REQUEST


# ── Judicial decision (separation from AI) ───────────────────────────

@pytest.mark.django_db
class TestJudicialDecision:
    CONFIRMATION = "I confirm this is the actual court decision, not an AI output."

    def test_reviewer_can_record_decision(self, reviewer_client, generated_report):
        response = reviewer_client.post(
            f"/api/reports/{generated_report.id}/judicial-decision/",
            {
                "judicial_decision": "The accused is convicted under Section 303 BNS. "
                                     "(SYNTHETIC TEST RECORD — NOT A REAL DECISION)",
                "confirmation": self.CONFIRMATION,
            },
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "recorded_at" in data
        assert "separation_notice" in data

    def test_decision_stored_separately(self, reviewer_client, generated_report):
        reviewer_client.post(
            f"/api/reports/{generated_report.id}/judicial-decision/",
            {
                "judicial_decision": "Test decision (synthetic).",
                "confirmation": self.CONFIRMATION,
            },
            format="json",
        )
        generated_report.refresh_from_db()
        assert generated_report.judicial_decision == "Test decision (synthetic)."
        # AI sections must not change
        for sec in generated_report.sections.all():
            assert "Test decision" not in sec.original_content

    def test_wrong_confirmation_rejected(self, reviewer_client, generated_report):
        response = reviewer_client.post(
            f"/api/reports/{generated_report.id}/judicial-decision/",
            {
                "judicial_decision": "Some decision.",
                "confirmation": "wrong confirmation text",
            },
            format="json",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_non_reviewer_cannot_record_decision(self, prosecution_client,
                                                   generated_report):
        response = prosecution_client.post(
            f"/api/reports/{generated_report.id}/judicial-decision/",
            {
                "judicial_decision": "Decision.",
                "confirmation": self.CONFIRMATION,
            },
            format="json",
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN


# ── HTML export ───────────────────────────────────────────────────────

@pytest.mark.django_db
class TestHTMLExport:
    def test_export_returns_html(self, prosecution_client, generated_report):
        response = prosecution_client.get(
            f"/api/reports/{generated_report.id}/export/html/"
        )
        assert response.status_code == status.HTTP_200_OK
        assert "text/html" in response["Content-Type"]

    def test_export_contains_disclaimer(self, prosecution_client, generated_report):
        response = prosecution_client.get(
            f"/api/reports/{generated_report.id}/export/html/"
        )
        html = response.content.decode("utf-8")
        assert "NOT A JUDICIAL ORDER" in html

    def test_export_contains_all_18_sections(self, prosecution_client, generated_report):
        response = prosecution_client.get(
            f"/api/reports/{generated_report.id}/export/html/"
        )
        html = response.content.decode("utf-8")
        for i in range(1, 19):
            assert f"§{i}." in html, f"Section {i} missing from HTML export."

    def test_export_unauthenticated_blocked(self, anon_client, generated_report):
        response = anon_client.get(
            f"/api/reports/{generated_report.id}/export/html/"
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_export_html_well_formed(self, prosecution_client, generated_report):
        response = prosecution_client.get(
            f"/api/reports/{generated_report.id}/export/html/"
        )
        html = response.content.decode("utf-8")
        assert "<!DOCTYPE html>" in html
        assert "<html" in html
        assert "</html>" in html
        assert "<body" in html
        assert "</body>" in html


# ── Generator unit tests ──────────────────────────────────────────────

@pytest.mark.django_db
class TestReportGeneratorUnit:
    def test_generator_produces_18_sections(self, case_with_analysis, prosecution_user):
        from apps.reports.services import generate_report
        case, analysis = case_with_analysis
        report = generate_report(case=case, analysis=analysis,
                                  requested_by=prosecution_user)
        assert report.sections.count() == 18

    def test_section_numbers_are_1_to_18(self, case_with_analysis, prosecution_user):
        from apps.reports.services import generate_report
        case, analysis = case_with_analysis
        report = generate_report(case=case, analysis=analysis,
                                  requested_by=prosecution_user)
        nums = sorted(report.sections.values_list("section_number", flat=True))
        assert nums == list(range(1, 19))

    def test_section_4_contains_statutory_provisions(self, case_with_analysis,
                                                       prosecution_user):
        from apps.reports.services import generate_report
        case, analysis = case_with_analysis
        report = generate_report(case=case, analysis=analysis,
                                  requested_by=prosecution_user)
        sec4 = report.sections.get(section_number=4)
        assert "statutory" in sec4.original_content.lower() or \
               "provision" in sec4.original_content.lower() or \
               "303" in sec4.original_content, (
            "Section 4 should contain statutory provisions or section references."
        )

    def test_section_18_left_for_reviewer(self, case_with_analysis, prosecution_user):
        from apps.reports.services import generate_report
        case, analysis = case_with_analysis
        report = generate_report(case=case, analysis=analysis,
                                  requested_by=prosecution_user)
        sec18 = report.sections.get(section_number=18)
        assert "AI-GENERATED DECISION SUPPORT" not in sec18.original_content
        assert "REVIEWER" in sec18.original_content.upper()

    def test_all_sections_have_content(self, case_with_analysis, prosecution_user):
        from apps.reports.services import generate_report
        case, analysis = case_with_analysis
        report = generate_report(case=case, analysis=analysis,
                                  requested_by=prosecution_user)
        for sec in report.sections.all():
            assert sec.original_content.strip() != "", (
                f"Section {sec.section_number} has empty content."
            )

    def test_report_title_set(self, case_with_analysis, prosecution_user):
        from apps.reports.services import generate_report
        case, analysis = case_with_analysis
        report = generate_report(case=case, analysis=analysis,
                                  requested_by=prosecution_user)
        assert report.report_title != ""
        assert case.title in report.report_title

    def test_report_linked_to_analysis(self, case_with_analysis, prosecution_user):
        from apps.reports.services import generate_report
        case, analysis = case_with_analysis
        report = generate_report(case=case, analysis=analysis,
                                  requested_by=prosecution_user)
        assert str(report.analysis_id) == str(analysis.id)

    def test_html_renderer_outputs_doctype(self, case_with_analysis, prosecution_user):
        from apps.reports.services import generate_report, render_report_html
        case, analysis = case_with_analysis
        report = generate_report(case=case, analysis=analysis,
                                  requested_by=prosecution_user)
        html = render_report_html(report)
        assert "<!DOCTYPE html>" in html
        assert "NOT A JUDICIAL ORDER" in html

    def test_html_contains_case_number(self, case_with_analysis, prosecution_user):
        from apps.reports.services import generate_report, render_report_html
        case, analysis = case_with_analysis
        report = generate_report(case=case, analysis=analysis,
                                  requested_by=prosecution_user)
        html = render_report_html(report)
        assert case.case_number in html

    def test_section_17_contains_uncertainty(self, case_with_analysis, prosecution_user):
        from apps.reports.services import generate_report
        case, analysis = case_with_analysis
        report = generate_report(case=case, analysis=analysis,
                                  requested_by=prosecution_user)
        sec17 = report.sections.get(section_number=17)
        content = sec17.original_content.lower()
        assert "limitation" in content or "uncertainty" in content or "not" in content

    def test_section_6_prosecution_arguments(self, case_with_analysis, prosecution_user):
        from apps.reports.services import generate_report
        case, analysis = case_with_analysis
        report = generate_report(case=case, analysis=analysis,
                                  requested_by=prosecution_user)
        sec6 = report.sections.get(section_number=6)
        assert "prosecution" in sec6.original_content.lower()

    def test_section_7_defence_arguments(self, case_with_analysis, prosecution_user):
        from apps.reports.services import generate_report
        case, analysis = case_with_analysis
        report = generate_report(case=case, analysis=analysis,
                                  requested_by=prosecution_user)
        sec7 = report.sections.get(section_number=7)
        assert "defence" in sec7.original_content.lower()
