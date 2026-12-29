"""
tests/test_reviews_api.py
──────────────────────────
Integration tests for the reviews (review session) API.

Covers:
- Start session
- List sessions
- Session detail
- Add review action (accept/reject/edit/flag hallucination)
- Complete session
- Session stats
- Permission checks
- Original AI text preservation

Run:
    pytest tests/test_reviews_api.py -v
"""

import pytest
from rest_framework import status


# ── Fixtures ──────────────────────────────────────────────────────────

@pytest.fixture
def case_with_finding(db, prosecution_user, defence_user):
    """Case with KB + completed analysis (has findings)."""
    from apps.cases.models import Case, CaseStage, CaseCategory
    from apps.legal_sources.models import Act, Section, VerificationStatus
    from apps.analysis.services import run_case_analysis
    from ai.llm.base_adapter import reset_adapter_cache

    case = Case.objects.create(
        case_number="REV/TEST/001",
        title="Review Test Case — Synthetic",
        category=CaseCategory.NON_BAILABLE,
        stage=CaseStage.CHARGE_FRAMING,
        is_synthetic=True,
        created_by=prosecution_user,
        incident_summary="Alleged theft BNS 303.",
    )
    act = Act.objects.create(code="BNS", full_name="Bharatiya Nyaya Sanhita", year=2023)
    Section.objects.create(
        act=act, section_number="303", heading="Theft",
        statutory_text="Whoever dishonestly takes movable property commits theft.",
        verification_status=VerificationStatus.EXTRACTED,
    )

    reset_adapter_cache()
    analysis = run_case_analysis(case=case, trigger="MANUAL",
                                  requested_by=prosecution_user)
    reset_adapter_cache()
    return case, analysis


@pytest.fixture
def review_session(db, case_with_finding, reviewer_user):
    from apps.reviews.models import ReviewSession
    case, analysis = case_with_finding
    return ReviewSession.objects.create(
        case=case, analysis=analysis, reviewer=reviewer_user,
    )


@pytest.fixture
def one_finding(case_with_finding):
    _, analysis = case_with_finding
    return analysis.findings.first()


# ── Start session ─────────────────────────────────────────────────────

@pytest.mark.django_db
class TestStartSession:
    def test_reviewer_can_start_session(self, reviewer_client, case_with_finding):
        case, analysis = case_with_finding
        response = reviewer_client.post("/api/reviews/sessions/start/", {
            "case":     str(case.id),
            "analysis": str(analysis.id),
        }, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data["status"] == "IN_PROGRESS"
        assert "id" in data

    def test_non_reviewer_cannot_start_session(self, prosecution_client, case_with_finding):
        case, _ = case_with_finding
        response = prosecution_client.post("/api/reviews/sessions/start/", {
            "case": str(case.id),
        }, format="json")
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_unauthenticated_blocked(self, anon_client, case_with_finding):
        case, _ = case_with_finding
        response = anon_client.post("/api/reviews/sessions/start/", {
            "case": str(case.id),
        }, format="json")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


# ── List & detail ──────────────────────────────────────────────────────

@pytest.mark.django_db
class TestSessionListing:
    def test_list_sessions_for_case(self, reviewer_client, case_with_finding, review_session):
        case, _ = case_with_finding
        response = reviewer_client.get(f"/api/reviews/sessions/?case={case.id}")
        assert response.status_code == status.HTTP_200_OK

    def test_session_detail(self, reviewer_client, review_session):
        response = reviewer_client.get(f"/api/reviews/sessions/{review_session.id}/")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["status"] == "IN_PROGRESS"
        assert "findings" in data


# ── Add review action ─────────────────────────────────────────────────

@pytest.mark.django_db
class TestReviewActions:
    def test_accept_finding(self, reviewer_client, review_session, one_finding):
        response = reviewer_client.post(
            f"/api/reviews/sessions/{review_session.id}/actions/",
            {
                "analysis_finding": str(one_finding.id),
                "action": "ACCEPT",
                "reason": "Finding is accurate.",
            },
            format="json",
        )
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data["action"] == "ACCEPT"
        assert data["original_text"] != ""  # original preserved

    def test_reject_finding(self, reviewer_client, review_session, one_finding):
        response = reviewer_client.post(
            f"/api/reviews/sessions/{review_session.id}/actions/",
            {
                "analysis_finding": str(one_finding.id),
                "action": "REJECT",
                "reason": "Finding is factually incorrect.",
            },
            format="json",
        )
        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["action"] == "REJECT"

    def test_edit_finding_preserves_original(self, reviewer_client, review_session, one_finding):
        original = one_finding.content
        response = reviewer_client.post(
            f"/api/reviews/sessions/{review_session.id}/actions/",
            {
                "analysis_finding": str(one_finding.id),
                "action": "EDIT",
                "revised_text": "Corrected text by reviewer.",
                "reason": "Minor correction.",
            },
            format="json",
        )
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        # Original text preserved in original_text
        assert data["original_text"] == original
        # Revised text stored separately
        assert data["revised_text"] == "Corrected text by reviewer."

    def test_flag_hallucination(self, reviewer_client, review_session, one_finding):
        response = reviewer_client.post(
            f"/api/reviews/sessions/{review_session.id}/actions/",
            {
                "analysis_finding": str(one_finding.id),
                "action": "FLAG_HALLUCINATION",
                "reason": "Citation does not exist in the KB.",
            },
            format="json",
        )
        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["action"] == "FLAG_HALLUCINATION"

    def test_mark_uncertain(self, reviewer_client, review_session, one_finding):
        response = reviewer_client.post(
            f"/api/reviews/sessions/{review_session.id}/actions/",
            {
                "analysis_finding": str(one_finding.id),
                "action": "MARK_UNCERTAIN",
                "reason": "Insufficient evidence to confirm.",
            },
            format="json",
        )
        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["action"] == "MARK_UNCERTAIN"

    def test_non_reviewer_cannot_add_action(self, prosecution_client, review_session, one_finding):
        response = prosecution_client.post(
            f"/api/reviews/sessions/{review_session.id}/actions/",
            {"analysis_finding": str(one_finding.id), "action": "ACCEPT"},
            format="json",
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_action_updates_finding_review_status(self, reviewer_client, review_session, one_finding):
        reviewer_client.post(
            f"/api/reviews/sessions/{review_session.id}/actions/",
            {"analysis_finding": str(one_finding.id), "action": "ACCEPT"},
            format="json",
        )
        one_finding.refresh_from_db()
        assert one_finding.review_status == "ACCEPTED"

    def test_ai_preserved_note_in_response(self, reviewer_client, review_session, one_finding):
        response = reviewer_client.post(
            f"/api/reviews/sessions/{review_session.id}/actions/",
            {"analysis_finding": str(one_finding.id), "action": "ACCEPT"},
            format="json",
        )
        assert "ai_preserved_note" in response.json()
        assert "never" in response.json()["ai_preserved_note"].lower()
        assert "retraining" in response.json()["ai_preserved_note"].lower()

    def test_used_for_training_defaults_false(self, reviewer_client, review_session, one_finding):
        response = reviewer_client.post(
            f"/api/reviews/sessions/{review_session.id}/actions/",
            {"analysis_finding": str(one_finding.id), "action": "ACCEPT"},
            format="json",
        )
        assert response.json()["used_for_training"] is False


# ── Complete session ──────────────────────────────────────────────────

@pytest.mark.django_db
class TestCompleteSession:
    def test_complete_session(self, reviewer_client, review_session):
        response = reviewer_client.post(
            f"/api/reviews/sessions/{review_session.id}/complete/",
            {"overall_comment": "Review complete with minor corrections."},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["status"] == "COMPLETED"
        assert response.json()["overall_comment"] != ""

    def test_cannot_complete_already_completed(self, reviewer_client, review_session):
        reviewer_client.post(f"/api/reviews/sessions/{review_session.id}/complete/")
        response = reviewer_client.post(f"/api/reviews/sessions/{review_session.id}/complete/")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_cannot_add_action_to_completed_session(self, reviewer_client, review_session, one_finding):
        reviewer_client.post(f"/api/reviews/sessions/{review_session.id}/complete/")
        response = reviewer_client.post(
            f"/api/reviews/sessions/{review_session.id}/actions/",
            {"analysis_finding": str(one_finding.id), "action": "ACCEPT"},
            format="json",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST


# ── Session stats ──────────────────────────────────────────────────────

@pytest.mark.django_db
class TestSessionStats:
    def test_stats_returns_counts(self, reviewer_client, review_session, one_finding):
        # Add one accept
        reviewer_client.post(
            f"/api/reviews/sessions/{review_session.id}/actions/",
            {"analysis_finding": str(one_finding.id), "action": "ACCEPT"},
            format="json",
        )
        response = reviewer_client.get(
            f"/api/reviews/sessions/{review_session.id}/stats/"
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["total_findings"] == 1
        assert data["accepted"] == 1
        assert data["rejected"] == 0
        assert data["hallucinations"] == 0


# ── Review action listing ──────────────────────────────────────────────

@pytest.mark.django_db
class TestReviewActionListing:
    def test_list_actions_by_case(self, reviewer_client, case_with_finding, review_session, one_finding):
        reviewer_client.post(
            f"/api/reviews/sessions/{review_session.id}/actions/",
            {"analysis_finding": str(one_finding.id), "action": "REJECT", "reason": "test"},
            format="json",
        )
        case, _ = case_with_finding
        response = reviewer_client.get(f"/api/reviews/actions/?case={case.id}")
        assert response.status_code == status.HTTP_200_OK

    def test_filter_actions_by_type(self, reviewer_client, case_with_finding, review_session, one_finding):
        reviewer_client.post(
            f"/api/reviews/sessions/{review_session.id}/actions/",
            {"analysis_finding": str(one_finding.id), "action": "FLAG_HALLUCINATION"},
            format="json",
        )
        case, _ = case_with_finding
        response = reviewer_client.get(
            f"/api/reviews/actions/?case={case.id}&action=FLAG_HALLUCINATION"
        )
        assert response.status_code == status.HTTP_200_OK
