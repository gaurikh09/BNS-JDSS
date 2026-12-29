"""
tests/test_permissions.py
──────────────────────────
Role-based access control tests.

Verifies that each role can only do what it's permitted to do.

Run:
    pytest tests/test_permissions.py -v
"""

import pytest
from rest_framework import status


@pytest.mark.django_db
class TestAuthEndpoints:
    def test_register_creates_user(self, anon_client):
        payload = {
            "username": "new_user",
            "email": "new@test.example",
            "first_name": "New",
            "last_name": "User",
            "password": "NewPass@2024!",
            "password2": "NewPass@2024!",
            "role": "RESEARCH",
        }
        response = anon_client.post("/api/auth/register/", payload, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["role"] == "RESEARCH"

    def test_login_returns_token(self, anon_client, prosecution_user):
        response = anon_client.post(
            "/api/auth/login/",
            {"username": "prosecution_test", "password": "ProsPass@123"},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert "access" in response.json()
        assert "refresh" in response.json()
        assert response.json()["user"]["role"] == "PROSECUTION"

    def test_wrong_password_rejected(self, anon_client, prosecution_user):
        response = anon_client.post(
            "/api/auth/login/",
            {"username": "prosecution_test", "password": "WrongPass"},
            format="json",
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_profile_requires_auth(self, anon_client):
        response = anon_client.get("/api/auth/profile/")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_profile_returns_own_data(self, prosecution_client, prosecution_user):
        response = prosecution_client.get("/api/auth/profile/")
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["username"] == prosecution_user.username


@pytest.mark.django_db
class TestUserManagement:
    def test_admin_can_list_users(self, admin_client):
        response = admin_client.get("/api/auth/users/")
        assert response.status_code == status.HTTP_200_OK

    def test_non_admin_cannot_list_users(self, prosecution_client, defence_client,
                                          reviewer_client, research_client):
        for client in (prosecution_client, defence_client, reviewer_client, research_client):
            response = client.get("/api/auth/users/")
            assert response.status_code == status.HTTP_403_FORBIDDEN, \
                f"Expected 403 but got {response.status_code}"


@pytest.mark.django_db
class TestCaseAccessControl:
    def test_unauthenticated_cannot_list_cases(self, anon_client):
        response = anon_client.get("/api/cases/")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_defence_cannot_see_prosecution_cases(self, defence_client, prosecution_user, db):
        """Defence user should not see cases created by the prosecution."""
        from apps.cases.models import Case
        Case.objects.create(
            case_number="PROS/ONLY/001",
            title="Prosecution Only Case",
            is_synthetic=True,
            created_by=prosecution_user,
        )
        response = defence_client.get("/api/cases/")
        results = response.json().get("results", [])
        for case in results:
            assert case["case_number"] != "PROS/ONLY/001"

    def test_research_user_can_list_own_cases(self, research_client, research_user, db):
        from apps.cases.models import Case
        Case.objects.create(
            case_number="RESEARCH/001",
            title="Research Case",
            is_synthetic=True,
            created_by=research_user,
        )
        response = research_client.get("/api/cases/")
        assert response.status_code == status.HTTP_200_OK


@pytest.mark.django_db
class TestDocumentPermissions:
    def test_reviewer_cannot_upload(self, reviewer_client, synthetic_case, tmp_path):
        """Reviewer role must not be able to upload documents."""
        txt_file = tmp_path / "reviewer_upload.txt"
        txt_file.write_text("Reviewer should not upload.", encoding="utf-8")
        with open(txt_file, "rb") as f:
            response = reviewer_client.post(
                "/api/documents/upload/",
                data={"case": str(synthetic_case.id), "document_type": "OTHER", "file": f},
                format="multipart",
            )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_defence_can_upload(self, defence_client, synthetic_case, tmp_path):
        """Defence role should be able to upload documents."""
        txt_file = tmp_path / "defence_upload.txt"
        txt_file.write_text("Defence document content.", encoding="utf-8")
        with open(txt_file, "rb") as f:
            response = defence_client.post(
                "/api/documents/upload/",
                data={"case": str(synthetic_case.id), "document_type": "PETITION", "file": f},
                format="multipart",
            )
        assert response.status_code == status.HTTP_201_CREATED

    def test_non_reviewer_cannot_correct_extraction(
        self, prosecution_client, synthetic_case, tmp_path
    ):
        """Only REVIEWER and ADMIN may correct extracted text."""
        # First upload a document as prosecution
        txt_file = tmp_path / "correct_test.txt"
        txt_file.write_text("Text to be corrected.", encoding="utf-8")
        with open(txt_file, "rb") as f:
            resp = prosecution_client.post(
                "/api/documents/upload/",
                data={"case": str(synthetic_case.id), "document_type": "OTHER", "file": f},
                format="multipart",
            )
        doc_id = resp.json()["id"]

        # Now try to correct page 1 as prosecution (not a reviewer)
        response = prosecution_client.post(
            f"/api/documents/{doc_id}/pages/1/correct/",
            {"corrected_text": "Fixed text.", "reason": "Test"},
            format="json",
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_reviewer_can_correct_extraction(
        self, reviewer_client, prosecution_client, synthetic_case, tmp_path
    ):
        """REVIEWER should be able to correct extracted text."""
        # Upload as prosecution
        txt_file = tmp_path / "reviewer_correct.txt"
        txt_file.write_text("Original extracted text.", encoding="utf-8")
        with open(txt_file, "rb") as f:
            resp = prosecution_client.post(
                "/api/documents/upload/",
                data={"case": str(synthetic_case.id), "document_type": "OTHER", "file": f},
                format="multipart",
            )
        doc_id = resp.json()["id"]

        # Correct as reviewer
        response = reviewer_client.post(
            f"/api/documents/{doc_id}/pages/1/correct/",
            {"corrected_text": "Corrected text by reviewer.", "reason": "OCR error"},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["corrected_text"] == "Corrected text by reviewer."
