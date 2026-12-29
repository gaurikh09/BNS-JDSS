"""
tests/test_cases_api.py
────────────────────────
Django integration tests for the cases API.

Run:
    pytest tests/test_cases_api.py -v
"""

import pytest
from django.urls import reverse
from rest_framework import status


@pytest.mark.django_db
class TestCaseRegistration:
    def test_prosecution_can_register_case(self, prosecution_client):
        """Prosecution user should be able to create a new case."""
        payload = {
            "case_number": "FIR/2024/TEST/001",
            "title": "State vs. Test Accused",
            "category": "NON_BAILABLE",
            "stage": "FIR_REGISTERED",
            "is_synthetic": True,
        }
        response = prosecution_client.post("/api/cases/", payload, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data["case_number"] == "FIR/2024/TEST/001"
        assert data["title"] == "State vs. Test Accused"
        assert "id" in data

    def test_unauthenticated_cannot_register_case(self, anon_client):
        """Unauthenticated requests must be rejected."""
        payload = {"case_number": "X/001", "title": "Test"}
        response = anon_client.post("/api/cases/", payload, format="json")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_duplicate_case_number_rejected(self, prosecution_client):
        """Two cases with the same case_number should not be allowed."""
        payload = {
            "case_number": "FIR/DUPLICATE/001",
            "title": "First Case",
            "is_synthetic": True,
        }
        prosecution_client.post("/api/cases/", payload, format="json")
        response = prosecution_client.post("/api/cases/", payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_case_with_nested_parties(self, prosecution_client):
        """Case creation should accept and save nested party data."""
        payload = {
            "case_number": "FIR/2024/PARTY/001",
            "title": "State vs. Party Test",
            "is_synthetic": True,
            "parties": [
                {"role": "ACCUSED", "name": "Fictional Accused"},
                {"role": "STATE", "name": "State (Synthetic)"},
            ],
        }
        response = prosecution_client.post("/api/cases/", payload, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert len(data["parties"]) == 2
        roles = {p["role"] for p in data["parties"]}
        assert "ACCUSED" in roles
        assert "STATE" in roles

    def test_required_fields_validated(self, prosecution_client):
        """Missing required fields should return 400."""
        response = prosecution_client.post("/api/cases/", {}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
class TestCaseListing:
    def test_admin_sees_all_cases(self, admin_client, prosecution_user, defence_user, db):
        """Admin should see cases created by all users."""
        from apps.cases.models import Case
        from rest_framework.test import APIClient

        # Create cases as different users
        Case.objects.create(
            case_number="CASE/A/001", title="Prosecution Case",
            is_synthetic=True, created_by=prosecution_user
        )
        Case.objects.create(
            case_number="CASE/D/001", title="Defence Case",
            is_synthetic=True, created_by=defence_user
        )

        response = admin_client.get("/api/cases/")
        assert response.status_code == status.HTTP_200_OK
        count = response.json().get("count", len(response.json().get("results", [])))
        assert count >= 2

    def test_prosecution_sees_own_cases_only(self, prosecution_client, prosecution_user, db):
        """Prosecution user should only see cases they created."""
        from apps.accounts.models import User, UserRole
        from apps.cases.models import Case

        other_user = User.objects.create_user(
            username="other_pros", email="o@t.example",
            password="x", role=UserRole.PROSECUTION
        )
        Case.objects.create(
            case_number="OTHER/001", title="Other User Case",
            is_synthetic=True, created_by=other_user
        )
        Case.objects.create(
            case_number="OWN/001", title="My Case",
            is_synthetic=True, created_by=prosecution_user
        )

        response = prosecution_client.get("/api/cases/")
        assert response.status_code == status.HTTP_200_OK
        results = response.json().get("results", [])
        for case in results:
            assert case["case_number"] != "OTHER/001"

    def test_reviewer_sees_all_cases(self, reviewer_client, prosecution_user, db):
        """Reviewer should see all cases."""
        from apps.cases.models import Case
        Case.objects.create(
            case_number="REV/001", title="Case for Reviewer",
            is_synthetic=True, created_by=prosecution_user
        )
        response = reviewer_client.get("/api/cases/")
        assert response.status_code == status.HTTP_200_OK


@pytest.mark.django_db
class TestCaseDetail:
    def test_retrieve_own_case(self, prosecution_client, synthetic_case):
        """Creator can retrieve their own case detail."""
        response = prosecution_client.get(f"/api/cases/{synthetic_case.id}/")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["case_number"] == synthetic_case.case_number

    def test_case_detail_includes_nested_data(self, prosecution_client, synthetic_case):
        """Case detail should include parties, events, and disputed_issues."""
        response = prosecution_client.get(f"/api/cases/{synthetic_case.id}/")
        data = response.json()
        assert "parties" in data
        assert "events" in data
        assert "disputed_issues" in data

    def test_admin_can_access_any_case(self, admin_client, synthetic_case):
        """Admin can access any case regardless of creator."""
        response = admin_client.get(f"/api/cases/{synthetic_case.id}/")
        assert response.status_code == status.HTTP_200_OK


@pytest.mark.django_db
class TestProceduralEvents:
    def test_add_procedural_event(self, prosecution_client, synthetic_case):
        """Users can add procedural events to a case."""
        payload = {
            "event_date": "2024-03-15",
            "event_type": "Bail Application Filed",
            "description": "Accused filed bail application before Magistrate.",
        }
        response = prosecution_client.post(
            f"/api/cases/{synthetic_case.id}/events/", payload, format="json"
        )
        assert response.status_code == status.HTTP_201_CREATED

    def test_event_with_stage_update(self, prosecution_client, synthetic_case):
        """An event with stage_after should update the case stage."""
        payload = {
            "event_date": "2024-04-01",
            "event_type": "Charge Sheet Filed",
            "description": "Police filed charge sheet.",
            "stage_after": "CHARGE_SHEET_FILED",
        }
        prosecution_client.post(
            f"/api/cases/{synthetic_case.id}/events/", payload, format="json"
        )
        synthetic_case.refresh_from_db()
        assert synthetic_case.stage == "CHARGE_SHEET_FILED"
