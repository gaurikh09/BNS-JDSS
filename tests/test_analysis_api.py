"""
tests/test_analysis_api.py
───────────────────────────
Integration tests for the case analysis REST API.

Covers:
- POST /api/analysis/run/ (trigger, snapshot, findings created)
- GET  /api/analysis/?case=<uuid> (list, filter by status)
- GET  /api/analysis/<id>/ (detail, findings included, disclaimer present)
- GET  /api/analysis/<id>/findings/ (list, filter by type)
- POST /api/analysis/<id>/findings/<id>/review/ (accept/reject/flag)
- GET  /api/analysis/latest/?case=<uuid>
- Role-based access control

Run:
    pytest tests/test_analysis_api.py -v
"""

import pytest
from rest_framework import status


# ── Fixtures ──────────────────────────────────────────────────────────

@pytest.fixture
def case_with_full_data(db, prosecution_user, defence_user):
    """Case with KB sections, submissions, evidence, witnesses."""
    from apps.cases.models import Case, CaseStage, CaseCategory
    from apps.legal_sources.models import Act, Section, VerificationStatus
    from apps.submissions.models import Submission, SubmissionParty, SubmissionType

    case = Case.objects.create(
        case_number="ANALYSIS/TEST/001",
        title="Analysis Test Case — Synthetic",
        category=CaseCategory.NON_BAILABLE,
        stage=CaseStage.CHARGE_FRAMING,
        is_synthetic=True,
        created_by=prosecution_user,
        incident_summary="Alleged theft and grievous hurt on 14 March 2024.",
        applicable_acts=["BNS", "BNSS"],
    )

    # KB sections
    act = Act.objects.create(code="BNS", full_name="Bharatiya Nyaya Sanhita", year=2023)
    Section.objects.create(
        act=act, section_number="303", heading="Theft",
        statutory_text=(
            "Whoever intending to take dishonestly any movable property out of "
            "the possession of any person without that person's consent moves "
            "that property in order to such taking is said to commit theft."
        ),
        punishment="Rigorous imprisonment not less than one year up to three years and fine.",
        bailable=False, cognizable=True,
        verification_status=VerificationStatus.EXTRACTED,
        source_url="https://example.com/bns",
    )
    Section.objects.create(
        act=act, section_number="115", heading="Voluntarily causing grievous hurt",
        statutory_text="Whoever voluntarily causes grievous hurt shall be punished.",
        punishment="Imprisonment up to seven years and fine.",
        bailable=False, cognizable=True,
        verification_status=VerificationStatus.EXTRACTED,
    )
    Section.objects.create(
        act=act, section_number="116", heading="Grievous hurt",
        statutory_text=(
            "The following kinds of hurt only are designated as grievous: "
            "fracture or dislocation of a bone or tooth; "
            "any hurt which endangers life or causes the sufferer to be during "
            "twenty days in severe bodily pain."
        ),
        verification_status=VerificationStatus.EXTRACTED,
    )

    # Submissions
    Submission.objects.create(
        case=case, party=SubmissionParty.PROSECUTION,
        submission_type=SubmissionType.WRITTEN_SUBMISSION,
        title="Prosecution Submission",
        summary="The accused committed theft under Section 303 BNS.",
        filed_by=prosecution_user,
    )
    Submission.objects.create(
        case=case, party=SubmissionParty.DEFENCE,
        submission_type=SubmissionType.WRITTEN_SUBMISSION,
        title="Defence Submission",
        summary="The charge of robbery is not made out. Accused disputes identification.",
        filed_by=defence_user,
    )

    return case


@pytest.fixture
def completed_analysis(db, case_with_full_data, prosecution_user):
    """A completed CaseAnalysis for the test case."""
    from apps.analysis.services import run_case_analysis
    from ai.llm.base_adapter import reset_adapter_cache
    reset_adapter_cache()
    analysis = run_case_analysis(
        case=case_with_full_data,
        trigger="MANUAL",
        requested_by=prosecution_user,
    )
    reset_adapter_cache()
    return analysis


@pytest.fixture
def one_finding(db, completed_analysis):
    return completed_analysis.findings.first()


# ── Trigger analysis ──────────────────────────────────────────────────

@pytest.mark.django_db
class TestRunAnalysis:
    def test_run_creates_analysis(self, prosecution_client, case_with_full_data):
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()
        response = prosecution_client.post("/api/analysis/run/", {
            "case":    str(case_with_full_data.id),
            "trigger": "MANUAL",
        }, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data["status"] == "COMPLETED"
        assert data["version"] >= 1
        assert "id" in data
        reset_adapter_cache()

    def test_run_returns_findings(self, prosecution_client, case_with_full_data):
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()
        response = prosecution_client.post("/api/analysis/run/", {
            "case": str(case_with_full_data.id),
        }, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert "findings" in data
        assert len(data["findings"]) >= 1
        reset_adapter_cache()

    def test_run_returns_disclaimer(self, prosecution_client, case_with_full_data):
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()
        response = prosecution_client.post("/api/analysis/run/", {
            "case": str(case_with_full_data.id),
        }, format="json")
        data = response.json()
        assert "disclaimer" in data
        assert "NOT a judicial order" in data["disclaimer"]
        assert "educational research prototype" in data["disclaimer"]
        reset_adapter_cache()

    def test_run_records_llm_model(self, prosecution_client, case_with_full_data):
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()
        response = prosecution_client.post("/api/analysis/run/", {
            "case": str(case_with_full_data.id),
        }, format="json")
        data = response.json()
        assert data["llm_model"] != ""
        assert data["template_version"] != ""
        reset_adapter_cache()

    def test_run_records_retrieval_sources(self, prosecution_client, case_with_full_data):
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()
        response = prosecution_client.post("/api/analysis/run/", {
            "case": str(case_with_full_data.id),
        }, format="json")
        data = response.json()
        assert data["sections_retrieved"] >= 1
        assert isinstance(data["retrieval_sources"], list)
        reset_adapter_cache()

    def test_run_stores_case_snapshot(self, prosecution_client, case_with_full_data):
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()
        response = prosecution_client.post("/api/analysis/run/", {
            "case": str(case_with_full_data.id),
        }, format="json")
        data = response.json()
        snap = data["case_snapshot"]
        assert snap["case_number"] == "ANALYSIS/TEST/001"
        assert "prosecution_claims" in snap
        assert "defence_claims" in snap
        reset_adapter_cache()

    def test_run_requires_case_param(self, prosecution_client):
        response = prosecution_client.post("/api/analysis/run/", {}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_run_unauthenticated_blocked(self, anon_client, case_with_full_data):
        response = anon_client.post("/api/analysis/run/", {
            "case": str(case_with_full_data.id),
        }, format="json")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_versions_increment(self, prosecution_client, case_with_full_data):
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()
        r1 = prosecution_client.post("/api/analysis/run/", {
            "case": str(case_with_full_data.id),
        }, format="json")
        reset_adapter_cache()
        r2 = prosecution_client.post("/api/analysis/run/", {
            "case": str(case_with_full_data.id),
        }, format="json")
        reset_adapter_cache()
        assert r1.json()["version"] < r2.json()["version"]


# ── Analysis listing ──────────────────────────────────────────────────

@pytest.mark.django_db
class TestAnalysisListing:
    def test_list_by_case(self, prosecution_client, case_with_full_data,
                          completed_analysis):
        response = prosecution_client.get(
            f"/api/analysis/?case={case_with_full_data.id}"
        )
        assert response.status_code == status.HTTP_200_OK
        results = response.json().get("results", response.json())
        ids = [r["id"] for r in (results if isinstance(results, list) else [])]
        assert str(completed_analysis.id) in ids

    def test_filter_by_status_completed(self, prosecution_client,
                                         case_with_full_data, completed_analysis):
        response = prosecution_client.get(
            f"/api/analysis/?case={case_with_full_data.id}&status=COMPLETED"
        )
        results = response.json().get("results", response.json())
        statuses = [r["status"] for r in (results if isinstance(results, list) else [])]
        assert all(s == "COMPLETED" for s in statuses)

    def test_list_unauthenticated_blocked(self, anon_client, case_with_full_data):
        response = anon_client.get(f"/api/analysis/?case={case_with_full_data.id}")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


# ── Analysis detail ───────────────────────────────────────────────────

@pytest.mark.django_db
class TestAnalysisDetail:
    def test_detail_contains_all_sections(self, prosecution_client, completed_analysis):
        response = prosecution_client.get(f"/api/analysis/{completed_analysis.id}/")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        required = {
            "id", "case", "version", "status", "llm_model",
            "retrieval_sources", "case_snapshot",
            "executive_summary", "key_questions",
            "missing_information", "uncertainty_statement",
            "findings", "disclaimer",
        }
        missing = required - set(data.keys())
        assert not missing, f"Missing keys in detail: {missing}"

    def test_executive_summary_labelled_ai_generated(self, prosecution_client,
                                                       completed_analysis):
        response = prosecution_client.get(f"/api/analysis/{completed_analysis.id}/")
        summary = response.json().get("executive_summary", "")
        assert "AI-GENERATED" in summary

    def test_uncertainty_statement_present(self, prosecution_client, completed_analysis):
        response = prosecution_client.get(f"/api/analysis/{completed_analysis.id}/")
        assert response.json()["uncertainty_statement"] != ""

    def test_disclaimer_present(self, prosecution_client, completed_analysis):
        response = prosecution_client.get(f"/api/analysis/{completed_analysis.id}/")
        disclaimer = response.json()["disclaimer"]
        assert "NOT a judicial order" in disclaimer
        assert "AI-generated" in disclaimer

    def test_findings_have_ai_label(self, prosecution_client, completed_analysis):
        response = prosecution_client.get(f"/api/analysis/{completed_analysis.id}/")
        findings = response.json()["findings"]
        for f in findings:
            assert "ai_label" in f
            assert "AI-GENERATED" in f["ai_label"]
            assert "NOT a court finding" in f["ai_label"]


# ── Finding listing and filtering ─────────────────────────────────────

@pytest.mark.django_db
class TestFindingListing:
    def test_list_all_findings(self, prosecution_client, completed_analysis):
        response = prosecution_client.get(
            f"/api/analysis/{completed_analysis.id}/findings/"
        )
        assert response.status_code == status.HTTP_200_OK
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        assert len(results) >= 1

    def test_filter_by_finding_type(self, prosecution_client, completed_analysis):
        # LEGAL_INGREDIENT findings should exist
        response = prosecution_client.get(
            f"/api/analysis/{completed_analysis.id}/findings/?type=LEGAL_INGREDIENT"
        )
        assert response.status_code == status.HTTP_200_OK
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        types = [r["finding_type"] for r in results]
        assert all(t == "LEGAL_INGREDIENT" for t in types)

    def test_filter_by_review_status(self, prosecution_client, completed_analysis):
        response = prosecution_client.get(
            f"/api/analysis/{completed_analysis.id}/findings/?review_status=PENDING"
        )
        assert response.status_code == status.HTTP_200_OK
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        statuses = [r["review_status"] for r in results]
        assert all(s == "PENDING" for s in statuses)

    def test_findings_ordered_by_sequence(self, prosecution_client, completed_analysis):
        response = prosecution_client.get(
            f"/api/analysis/{completed_analysis.id}/findings/"
        )
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        seqs = [r["sequence"] for r in results]
        assert seqs == sorted(seqs)

    def test_uncertainty_finding_present(self, prosecution_client, completed_analysis):
        response = prosecution_client.get(
            f"/api/analysis/{completed_analysis.id}/findings/?type=UNCERTAINTY"
        )
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        assert len(results) >= 1, "At least one UNCERTAINTY finding must be present."


# ── Human review of findings ──────────────────────────────────────────

@pytest.mark.django_db
class TestFindingReview:
    def test_reviewer_can_accept_finding(self, reviewer_client, completed_analysis,
                                          one_finding):
        response = reviewer_client.post(
            f"/api/analysis/{completed_analysis.id}/findings/{one_finding.id}/review/",
            {"review_status": "ACCEPTED", "reviewer_note": "Confirmed correct."},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["review_status"] == "ACCEPTED"

    def test_reviewer_can_flag_hallucination(self, reviewer_client, completed_analysis,
                                              one_finding):
        response = reviewer_client.post(
            f"/api/analysis/{completed_analysis.id}/findings/{one_finding.id}/review/",
            {"review_status": "FLAGGED_HALLUCINATION",
             "reviewer_note": "Citation not found in official text."},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["review_status"] == "FLAGGED_HALLUCINATION"

    def test_reviewer_can_reject_finding(self, reviewer_client, completed_analysis,
                                          one_finding):
        response = reviewer_client.post(
            f"/api/analysis/{completed_analysis.id}/findings/{one_finding.id}/review/",
            {"review_status": "REJECTED", "reviewer_note": "Factually incorrect."},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["review_status"] == "REJECTED"

    def test_non_reviewer_cannot_review(self, prosecution_client, completed_analysis,
                                         one_finding):
        response = prosecution_client.post(
            f"/api/analysis/{completed_analysis.id}/findings/{one_finding.id}/review/",
            {"review_status": "ACCEPTED"},
            format="json",
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_invalid_review_status_rejected(self, reviewer_client, completed_analysis,
                                             one_finding):
        response = reviewer_client.post(
            f"/api/analysis/{completed_analysis.id}/findings/{one_finding.id}/review/",
            {"review_status": "NONSENSE"},
            format="json",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_original_content_preserved_after_review(self, reviewer_client,
                                                       completed_analysis, one_finding):
        original_content = one_finding.content
        reviewer_client.post(
            f"/api/analysis/{completed_analysis.id}/findings/{one_finding.id}/review/",
            {"review_status": "EDITED", "reviewer_note": "Minor correction."},
            format="json",
        )
        one_finding.refresh_from_db()
        assert one_finding.content == original_content, (
            "Original AI content must be preserved; only review_status and "
            "reviewer_note may change."
        )


# ── Latest analysis endpoint ──────────────────────────────────────────

@pytest.mark.django_db
class TestLatestAnalysis:
    def test_latest_returns_highest_version(self, prosecution_client,
                                             case_with_full_data, completed_analysis):
        response = prosecution_client.get(
            f"/api/analysis/latest/?case={case_with_full_data.id}"
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["id"] == str(completed_analysis.id)

    def test_latest_requires_case_param(self, prosecution_client):
        response = prosecution_client.get("/api/analysis/latest/")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_latest_404_when_no_analysis(self, prosecution_client, synthetic_case):
        response = prosecution_client.get(
            f"/api/analysis/latest/?case={synthetic_case.id}"
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_latest_unauthenticated_blocked(self, anon_client, case_with_full_data):
        response = anon_client.get(
            f"/api/analysis/latest/?case={case_with_full_data.id}"
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
