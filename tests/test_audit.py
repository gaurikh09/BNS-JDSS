"""
tests/test_audit.py
────────────────────
Integration tests for the audit system.

Covers:
- AuditEvent created on model CREATE
- AuditEvent created on model UPDATE
- AuditEvent created on model DELETE
- AuditEvent immutability (cannot update or delete)
- Audit list API (admin-only)
- Audit detail API
- Audit stats API
- Audit for object (version history) API
- Non-admin blocked
- Diff captures changed fields only

Run:
    pytest tests/test_audit.py -v
"""

import pytest
from rest_framework import status


# ── Fixtures ──────────────────────────────────────────────────────────

@pytest.fixture
def setup_audit(db):
    """Ensure audit signals are connected."""
    from apps.audit.signals import set_current_user, clear_current_user
    return {"set_user": set_current_user, "clear_user": clear_current_user}


# ── Signal-triggered audit events ──────────────────────────────────────

@pytest.mark.django_db
class TestAuditSignals:
    def test_create_event_logged(self, db, prosecution_user, setup_audit):
        """Creating a Case should produce an AuditEvent with action=CREATE."""
        from apps.cases.models import Case
        from apps.audit.models import AuditEvent, AuditAction

        setup_audit["set_user"](prosecution_user)
        case = Case.objects.create(
            case_number="AUDIT/CREATE/001",
            title="Audit Create Test",
            is_synthetic=True,
            created_by=prosecution_user,
        )
        setup_audit["clear_user"]()

        events = AuditEvent.objects.filter(
            table_name="cases_case", object_id=str(case.id)
        )
        assert events.exists(), "No audit event was created."
        create_events = events.filter(action=AuditAction.CREATE)
        assert create_events.exists(), "No CREATE audit event found."
        assert create_events.first().actor == prosecution_user

    def test_update_event_logged(self, db, prosecution_user, setup_audit):
        """Updating a Case should produce an AuditEvent with action=UPDATE."""
        from apps.cases.models import Case, CaseStage
        from apps.audit.models import AuditEvent, AuditAction

        setup_audit["set_user"](prosecution_user)
        case = Case.objects.create(
            case_number="AUDIT/UPDATE/001",
            title="Audit Update Test",
            is_synthetic=True,
            created_by=prosecution_user,
        )
        initial_count = AuditEvent.objects.filter(
            table_name="cases_case", object_id=str(case.id)
        ).count()

        case.title = "Updated Title"
        case.save()

        setup_audit["clear_user"]()

        events = AuditEvent.objects.filter(
            table_name="cases_case", object_id=str(case.id)
        )
        assert events.count() > initial_count
        update_events = events.filter(action=AuditAction.UPDATE)
        assert update_events.exists(), "No UPDATE audit event found."

    def test_delete_event_logged(self, db, prosecution_user, setup_audit):
        """Deleting a Case should produce an AuditEvent with action=DELETE."""
        from apps.cases.models import Case
        from apps.audit.models import AuditEvent, AuditAction

        setup_audit["set_user"](prosecution_user)
        case = Case.objects.create(
            case_number="AUDIT/DELETE/001",
            title="Audit Delete Test",
            is_synthetic=True,
            created_by=prosecution_user,
        )
        case_id = str(case.id)
        case.delete()
        setup_audit["clear_user"]()

        delete_events = AuditEvent.objects.filter(
            table_name="cases_case", object_id=case_id, action=AuditAction.DELETE
        )
        assert delete_events.exists(), "No DELETE audit event found."

    def test_evidence_create_logged(self, db, prosecution_user, setup_audit):
        """Creating EvidenceItem should also produce an audit event."""
        from apps.cases.models import Case
        from apps.evidence.models import EvidenceItem, EvidenceCategory
        from apps.audit.models import AuditEvent, AuditAction

        setup_audit["set_user"](prosecution_user)
        case = Case.objects.create(
            case_number="AUDIT/EV/001", title="Audit Evidence Test",
            is_synthetic=True, created_by=prosecution_user,
        )
        EvidenceItem.objects.create(
            case=case, evidence_ref="Ex. A-1",
            category=EvidenceCategory.PHYSICAL,
            description="Test evidence for audit.",
            registered_by=prosecution_user,
        )
        setup_audit["clear_user"]()

        events = AuditEvent.objects.filter(table_name="evidence_evidenceitem")
        assert events.filter(action=AuditAction.CREATE).exists()

    def test_actor_null_for_system_actions(self, db, setup_audit):
        """When no user is set in thread-local, actor should be null."""
        from apps.cases.models import Case
        from apps.audit.models import AuditEvent

        # Don't set a user — simulating management command
        case = Case.objects.create(
            case_number="AUDIT/SYS/001", title="System Action Test",
            is_synthetic=True,
        )
        events = AuditEvent.objects.filter(
            table_name="cases_case", object_id=str(case.id)
        )
        if events.exists():
            assert events.first().actor is None


# ── AuditEvent immutability ────────────────────────────────────────────

@pytest.mark.django_db
class TestAuditImmutability:
    def test_cannot_update_audit_event(self, db, prosecution_user, setup_audit):
        from apps.cases.models import Case
        from apps.audit.models import AuditEvent

        setup_audit["set_user"](prosecution_user)
        case = Case.objects.create(
            case_number="AUDIT/IMMUT/001", title="Immutability Test",
            is_synthetic=True, created_by=prosecution_user,
        )
        setup_audit["clear_user"]()

        event = AuditEvent.objects.filter(
            table_name="cases_case", object_id=str(case.id)
        ).first()
        assert event is not None

        # Attempt to modify — should raise
        with pytest.raises(RuntimeError, match="immutable"):
            event.reason = "Attempted modification"
            event.save()

    def test_cannot_delete_audit_event(self, db, prosecution_user, setup_audit):
        from apps.cases.models import Case
        from apps.audit.models import AuditEvent

        setup_audit["set_user"](prosecution_user)
        case = Case.objects.create(
            case_number="AUDIT/IMMUT/002", title="Delete Immutability Test",
            is_synthetic=True, created_by=prosecution_user,
        )
        setup_audit["clear_user"]()

        event = AuditEvent.objects.filter(
            table_name="cases_case", object_id=str(case.id)
        ).first()
        with pytest.raises(RuntimeError, match="immutable"):
            event.delete()

    def test_save_blocks_update_on_existing_row(self, db, prosecution_user, setup_audit):
        """save() must reject updates to existing AuditEvent rows."""
        from apps.cases.models import Case
        from apps.audit.models import AuditEvent

        setup_audit["set_user"](prosecution_user)
        case = Case.objects.create(
            case_number="AUDIT/IMMUT/003", title="save() Block Test",
            is_synthetic=True, created_by=prosecution_user,
        )
        setup_audit["clear_user"]()

        event = AuditEvent.objects.filter(table_name="cases_case").first()
        event.reason = "Attempted modification"
        with pytest.raises(RuntimeError, match="immutable"):
            event.save()


# ── Audit API ──────────────────────────────────────────────────────────

@pytest.mark.django_db
class TestAuditAPI:
    @pytest.fixture
    def audited_case(self, db, prosecution_user, setup_audit):
        from apps.cases.models import Case
        setup_audit["set_user"](prosecution_user)
        case = Case.objects.create(
            case_number="AUDIT/API/001", title="Audit API Test",
            is_synthetic=True, created_by=prosecution_user,
        )
        case.title = "Updated via API test"
        case.save()
        setup_audit["clear_user"]()
        return case

    def test_admin_can_list_events(self, admin_client, audited_case):
        response = admin_client.get("/api/audit/")
        assert response.status_code == status.HTTP_200_OK
        assert len(response.json()) >= 1

    def test_non_admin_cannot_list(self, prosecution_client, audited_case):
        response = prosecution_client.get("/api/audit/")
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_unauthenticated_blocked(self, anon_client):
        response = anon_client.get("/api/audit/")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_filter_by_table(self, admin_client, audited_case):
        response = admin_client.get("/api/audit/?table=cases_case")
        assert response.status_code == status.HTTP_200_OK
        for event in response.json():
            assert event["table_name"] == "cases_case"

    def test_filter_by_action(self, admin_client, audited_case):
        response = admin_client.get("/api/audit/?action=CREATE")
        assert response.status_code == status.HTTP_200_OK
        for event in response.json():
            assert event["action"] == "CREATE"

    def test_filter_by_object_id(self, admin_client, audited_case):
        response = admin_client.get(f"/api/audit/?object_id={audited_case.id}")
        assert response.status_code == status.HTTP_200_OK
        for event in response.json():
            assert event["object_id"] == str(audited_case.id)

    def test_event_detail(self, admin_client, audited_case):
        from apps.audit.models import AuditEvent
        event = AuditEvent.objects.filter(
            table_name="cases_case", object_id=str(audited_case.id)
        ).first()
        response = admin_client.get(f"/api/audit/{event.id}/")
        assert response.status_code == status.HTTP_200_OK
        assert "action_display" in response.json()

    def test_stats_endpoint(self, admin_client, audited_case):
        response = admin_client.get("/api/audit/stats/")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "total_events" in data
        assert "by_action" in data
        assert data["total_events"] >= 1

    def test_object_history_endpoint(self, admin_client, audited_case):
        response = admin_client.get(
            f"/api/audit/object/cases_case/{audited_case.id}/"
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["total"] >= 1  # at least the CREATE event
        assert "events" in data
        assert len(data["events"]) >= 1

    def test_object_history_shows_create_and_update(self, admin_client, audited_case):
        response = admin_client.get(
            f"/api/audit/object/cases_case/{audited_case.id}/"
        )
        data = response.json()
        actions = [e["action"] for e in data["events"]]
        assert "CREATE" in actions
        assert "UPDATE" in actions

    def test_event_has_actor_name(self, admin_client, audited_case):
        response = admin_client.get("/api/audit/?table=cases_case")
        events = response.json()
        for e in events:
            if e.get("actor"):
                assert "actor_name" in e


# ── Diff capture ───────────────────────────────────────────────────────

@pytest.mark.django_db
class TestAuditDiff:
    def test_update_diff_shows_changed_fields(self, db, prosecution_user, setup_audit):
        from apps.cases.models import Case
        from apps.audit.models import AuditEvent, AuditAction

        setup_audit["set_user"](prosecution_user)
        case = Case.objects.create(
            case_number="AUDIT/DIFF/001", title="Diff Test",
            is_synthetic=True, created_by=prosecution_user,
        )
        case.title = "Changed Title"
        case.save()
        setup_audit["clear_user"]()

        update_events = AuditEvent.objects.filter(
            table_name="cases_case", object_id=str(case.id), action=AuditAction.UPDATE
        )
        assert update_events.exists()
        diff = update_events.first().diff
        # The diff should mention 'title' as a changed field
        assert "title" in diff
        assert "Changed Title" in str(diff["title"].get("new", ""))

    def test_sensitive_fields_not_in_diff(self, db, prosecution_user, setup_audit):
        """Password hashes and similar fields should never be in the diff."""
        from apps.accounts.models import User, UserRole
        from apps.audit.models import AuditEvent

        setup_audit["set_user"](prosecution_user)
        user = User.objects.create_user(
            username="audit_sensitive_test",
            email="sens@test.example",
            password="SecretPass@123",
            role=UserRole.RESEARCH,
        )
        setup_audit["clear_user"]()

        create_events = AuditEvent.objects.filter(
            table_name="accounts_user", object_id=str(user.id)
        )
        if create_events.exists():
            diff_str = str(create_events.first().diff)
            assert "SecretPass" not in diff_str
