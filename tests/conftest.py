"""
tests/conftest.py
──────────────────
Shared pytest fixtures for all BNS-JDSS tests.
"""

import os
import django
import pytest
from pathlib import Path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")


# pytest-django automatically runs migrations before each test that uses `db`.
# No override needed — removing the session-scoped stub that was blocking it.


# ── User factories ────────────────────────────────────────────────────

@pytest.fixture
def admin_user(db):
    from apps.accounts.models import User, UserRole
    return User.objects.create_user(
        username="admin_test",
        email="admin@test.example",
        password="AdminPass@123",
        role=UserRole.ADMIN,
        first_name="Admin",
        last_name="Test",
    )


@pytest.fixture
def prosecution_user(db):
    from apps.accounts.models import User, UserRole
    return User.objects.create_user(
        username="prosecution_test",
        email="prosecution@test.example",
        password="ProsPass@123",
        role=UserRole.PROSECUTION,
        first_name="Prosecution",
        last_name="Test",
    )


@pytest.fixture
def defence_user(db):
    from apps.accounts.models import User, UserRole
    return User.objects.create_user(
        username="defence_test",
        email="defence@test.example",
        password="DefPass@123",
        role=UserRole.DEFENCE,
        first_name="Defence",
        last_name="Test",
    )


@pytest.fixture
def reviewer_user(db):
    from apps.accounts.models import User, UserRole
    return User.objects.create_user(
        username="reviewer_test",
        email="reviewer@test.example",
        password="RevPass@123",
        role=UserRole.REVIEWER,
        first_name="Reviewer",
        last_name="Test",
    )


@pytest.fixture
def research_user(db):
    from apps.accounts.models import User, UserRole
    return User.objects.create_user(
        username="research_test",
        email="research@test.example",
        password="ResPass@123",
        role=UserRole.RESEARCH,
        first_name="Research",
        last_name="Test",
    )


# ── API client helpers ─────────────────────────────────────────────────

@pytest.fixture
def api_client():
    from rest_framework.test import APIClient
    return APIClient()


@pytest.fixture
def admin_client(admin_user):
    """Each role fixture creates its OWN APIClient so multiple clients in one test don't clash."""
    from rest_framework.test import APIClient
    client = APIClient()
    client.force_authenticate(user=admin_user)
    return client


@pytest.fixture
def prosecution_client(prosecution_user):
    from rest_framework.test import APIClient
    client = APIClient()
    client.force_authenticate(user=prosecution_user)
    return client


@pytest.fixture
def defence_client(defence_user):
    from rest_framework.test import APIClient
    client = APIClient()
    client.force_authenticate(user=defence_user)
    return client


@pytest.fixture
def reviewer_client(reviewer_user):
    from rest_framework.test import APIClient
    client = APIClient()
    client.force_authenticate(user=reviewer_user)
    return client


@pytest.fixture
def research_client(research_user):
    from rest_framework.test import APIClient
    client = APIClient()
    client.force_authenticate(user=research_user)
    return client


@pytest.fixture
def anon_client():
    from rest_framework.test import APIClient
    return APIClient()


# ── Case factory ──────────────────────────────────────────────────────

@pytest.fixture
def synthetic_case(db, prosecution_user):
    from apps.cases.models import Case, CaseStage, CaseCategory
    return Case.objects.create(
        case_number="TEST/2024/001",
        title="Test Case — State vs. Fictional Accused",
        category=CaseCategory.NON_BAILABLE,
        stage=CaseStage.INVESTIGATION,
        is_synthetic=True,
        created_by=prosecution_user,
        incident_date="2024-03-14",
    )


# ── Sample text content ────────────────────────────────────────────────

SAMPLE_FIR_TEXT = """
FIRST INFORMATION REPORT (SYNTHETIC)
FIR No: TEST/2024/001
Date: 14 March 2024
Complainant: Meena Verma (Synthetic)
Offence: Alleged theft and assault.
This is a synthetic test document.
""".strip()


@pytest.fixture
def sample_txt_file(tmp_path):
    """Returns a real temp .txt file path with FIR-like content."""
    p = tmp_path / "test_fir.txt"
    p.write_text(SAMPLE_FIR_TEXT, encoding="utf-8")
    return str(p)
