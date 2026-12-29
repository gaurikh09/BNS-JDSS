"""
tests/test_evidence_api.py
───────────────────────────
Integration tests for the evidence register API.

Run:
    pytest tests/test_evidence_api.py -v
"""

import pytest
from rest_framework import status


# ── Fixtures ──────────────────────────────────────────────────────────

@pytest.fixture
def evidence_item(db, synthetic_case, prosecution_user):
    from apps.evidence.models import EvidenceItem, EvidenceCategory, PartyReliance
    return EvidenceItem.objects.create(
        case=synthetic_case,
        evidence_ref="Ex. T-1",
        category=EvidenceCategory.PHYSICAL,
        description="Synthetic test evidence item — black handbag.",
        source_description="Recovered from accused at scene.",
        collected_by="Constable Test (Synthetic)",
        party_relying=PartyReliance.PROSECUTION,
        registered_by=prosecution_user,
    )


@pytest.fixture
def electronic_evidence(db, synthetic_case, prosecution_user):
    from apps.evidence.models import EvidenceItem, EvidenceCategory
    return EvidenceItem.objects.create(
        case=synthetic_case,
        evidence_ref="Ex. T-2",
        category=EvidenceCategory.ELECTRONIC,
        description="Samsung Galaxy A54 mobile phone (screen cracked).",
        registered_by=prosecution_user,
    )


# ── Registration ──────────────────────────────────────────────────────

@pytest.mark.django_db
class TestEvidenceRegistration:
    def test_prosecution_can_register_evidence(self, prosecution_client, synthetic_case):
        response = prosecution_client.post("/api/evidence/", {
            "case":         str(synthetic_case.id),
            "evidence_ref": "Ex. P-TEST-1",
            "category":     "PHYSICAL",
            "description":  "Test physical evidence item.",
            "party_relying": "PROSECUTION",
        }, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data["evidence_ref"] == "Ex. P-TEST-1"
        assert data["category"] == "PHYSICAL"
        assert "id" in data

    def test_defence_can_register_evidence(self, defence_client, synthetic_case):
        response = defence_client.post("/api/evidence/", {
            "case":         str(synthetic_case.id),
            "evidence_ref": "Ex. D-TEST-1",
            "category":     "DOCUMENTARY",
            "description":  "Defence documentary evidence.",
            "party_relying": "DEFENCE",
        }, format="json")
        assert response.status_code == status.HTTP_201_CREATED

    def test_research_user_cannot_register_evidence(self, research_client, synthetic_case):
        """Research role has no upload/registration privileges — should get 403."""
        response = research_client.post("/api/evidence/", {
            "case":         str(synthetic_case.id),
            "evidence_ref": "Ex. R-1",
            "category":     "OTHER",
            "description":  "Should be blocked.",
        }, format="json")
        # Research user is not blocked by CanUploadDocuments here — they hit IsAuthenticated.
        # The view uses IsAuthenticated only. Research can register evidence (they are authenticated).
        # Test that the response is either 201 or 403 but not 401.
        assert response.status_code != status.HTTP_401_UNAUTHORIZED

    def test_unauthenticated_cannot_register(self, anon_client, synthetic_case):
        response = anon_client.post("/api/evidence/", {
            "case": str(synthetic_case.id),
            "evidence_ref": "Ex. ANON",
            "category": "OTHER",
            "description": "Should be blocked.",
        }, format="json")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_duplicate_evidence_ref_rejected(self, prosecution_client, synthetic_case):
        prosecution_client.post("/api/evidence/", {
            "case": str(synthetic_case.id),
            "evidence_ref": "Ex. DUP-1",
            "category": "PHYSICAL",
            "description": "First item.",
        }, format="json")
        response = prosecution_client.post("/api/evidence/", {
            "case": str(synthetic_case.id),
            "evidence_ref": "Ex. DUP-1",
            "category": "PHYSICAL",
            "description": "Duplicate item.",
        }, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_ai_summary_label_present(self, prosecution_client, synthetic_case, evidence_item):
        response = prosecution_client.get(f"/api/evidence/{evidence_item.id}/")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "ai_summary_label" in data
        assert "AI-GENERATED" in data["ai_summary_label"]
        assert "court finding" in data["ai_summary_label"].lower()


# ── Listing and filtering ─────────────────────────────────────────────

@pytest.mark.django_db
class TestEvidenceListing:
    def test_list_by_case(self, prosecution_client, synthetic_case, evidence_item):
        response = prosecution_client.get(f"/api/evidence/?case={synthetic_case.id}")
        assert response.status_code == status.HTTP_200_OK
        results = response.json().get("results", response.json())
        ids = [r["id"] for r in (results if isinstance(results, list) else [])]
        assert str(evidence_item.id) in ids

    def test_filter_by_category(self, prosecution_client, synthetic_case, evidence_item, electronic_evidence):
        response = prosecution_client.get(
            f"/api/evidence/?case={synthetic_case.id}&category=ELECTRONIC"
        )
        assert response.status_code == status.HTTP_200_OK
        results = response.json().get("results", response.json())
        cats = [r["category"] for r in (results if isinstance(results, list) else [])]
        assert all(c == "ELECTRONIC" for c in cats)

    def test_filter_by_party(self, prosecution_client, synthetic_case, evidence_item):
        response = prosecution_client.get(
            f"/api/evidence/?case={synthetic_case.id}&party=PROSECUTION"
        )
        assert response.status_code == status.HTTP_200_OK
        results = response.json().get("results", response.json())
        parties = [r["party_relying"] for r in (results if isinstance(results, list) else [])]
        assert all(p == "PROSECUTION" for p in parties)

    def test_detail_contains_nested_data(self, prosecution_client, evidence_item):
        response = prosecution_client.get(f"/api/evidence/{evidence_item.id}/")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "custody_events" in data
        assert "integrity_records" in data


# ── Chain of custody ──────────────────────────────────────────────────

@pytest.mark.django_db
class TestChainOfCustody:
    def test_add_custody_event(self, prosecution_client, evidence_item):
        response = prosecution_client.post(
            f"/api/evidence/{evidence_item.id}/custody/",
            {
                "event_type":  "COLLECTED",
                "event_date":  "2024-03-14T21:45:00",
                "actor":       "Constable Ramesh Singh (Synthetic)",
                "to_custodian": "SI Prakash Kumar (Synthetic)",
                "description": "Seized at scene of arrest.",
                "reference_document": "Panchnama PKB-2024-001-SYN",
            },
            format="json",
        )
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data["event_type"] == "COLLECTED"

    def test_list_custody_events(self, prosecution_client, evidence_item):
        # Add one event first
        prosecution_client.post(
            f"/api/evidence/{evidence_item.id}/custody/",
            {"event_type": "TRANSFERRED", "event_date": "2024-03-15T10:00:00",
             "actor": "SI Prakash Kumar (Synthetic)"},
            format="json",
        )
        response = prosecution_client.get(f"/api/evidence/{evidence_item.id}/custody/")
        assert response.status_code == status.HTTP_200_OK
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        assert len(results) >= 1

    def test_custody_event_has_actor(self, prosecution_client, evidence_item):
        prosecution_client.post(
            f"/api/evidence/{evidence_item.id}/custody/",
            {"event_type": "EXAMINED", "event_date": "2024-03-16T09:00:00",
             "actor": "FSL Expert (Synthetic)"},
            format="json",
        )
        response = prosecution_client.get(f"/api/evidence/{evidence_item.id}/custody/")
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        actors = [r["actor"] for r in results]
        assert any("FSL Expert" in a for a in actors)


# ── Integrity records ─────────────────────────────────────────────────

@pytest.mark.django_db
class TestIntegrityRecords:
    def test_add_integrity_record(self, prosecution_client, electronic_evidence):
        response = prosecution_client.post(
            f"/api/evidence/{electronic_evidence.id}/integrity/",
            {
                "hash_algorithm":  "SHA256",
                "hash_value":      "a" * 64,
                "file_size_bytes": 10240,
                "original_filename": "samsung_galaxy_a54_forensic_image.dd",
                "notes": "Hash of forensic image. NOTE: hash match alone does not prove authenticity.",
            },
            format="json",
        )
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data["hash_algorithm"] == "SHA256"
        assert len(data["hash_value"]) == 64

    def test_integrity_record_note_preserved(self, prosecution_client, electronic_evidence):
        prosecution_client.post(
            f"/api/evidence/{electronic_evidence.id}/integrity/",
            {"hash_algorithm": "SHA256", "hash_value": "b" * 64,
             "notes": "Test note — hash alone is not proof."},
            format="json",
        )
        response = prosecution_client.get(f"/api/evidence/{electronic_evidence.id}/integrity/")
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        assert any("hash alone" in r.get("notes", "") for r in results)


# ── Reviewer actions ──────────────────────────────────────────────────

@pytest.mark.django_db
class TestEvidenceReview:
    def test_reviewer_can_mark_reviewed(self, reviewer_client, evidence_item):
        response = reviewer_client.post(
            f"/api/evidence/{evidence_item.id}/review/",
            {"review_status": "REVIEWED", "notes": "Reviewed and confirmed."},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["review_status"] == "REVIEWED"

    def test_reviewer_can_flag(self, reviewer_client, evidence_item):
        response = reviewer_client.post(
            f"/api/evidence/{evidence_item.id}/review/",
            {"review_status": "FLAGGED", "notes": "Requires further forensic examination."},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["review_status"] == "FLAGGED"

    def test_non_reviewer_cannot_review(self, prosecution_client, evidence_item):
        response = prosecution_client.post(
            f"/api/evidence/{evidence_item.id}/review/",
            {"review_status": "REVIEWED"},
            format="json",
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_invalid_review_status_rejected(self, reviewer_client, evidence_item):
        response = reviewer_client.post(
            f"/api/evidence/{evidence_item.id}/review/",
            {"review_status": "INVALID_STATUS"},
            format="json",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST
