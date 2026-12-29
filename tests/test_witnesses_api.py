"""
tests/test_witnesses_api.py
────────────────────────────
Integration tests for the witness management API and the
inconsistency detection module.

Run:
    pytest tests/test_witnesses_api.py -v
"""

import pytest
from rest_framework import status


# ── Fixtures ──────────────────────────────────────────────────────────

@pytest.fixture
def witness(db, synthetic_case, prosecution_user):
    from apps.witnesses.models import Witness, WitnessRole, WitnessPartyAlignment
    return Witness.objects.create(
        case=synthetic_case,
        name="Test Eyewitness (Synthetic)",
        age=35,
        role=WitnessRole.EYEWITNESS,
        party_alignment=WitnessPartyAlignment.PROSECUTION,
        relationship_to_case="Bystander who saw the alleged incident.",
        is_protected=False,
        registered_by=prosecution_user,
    )


@pytest.fixture
def protected_witness(db, synthetic_case, prosecution_user):
    from apps.witnesses.models import Witness, WitnessRole
    return Witness.objects.create(
        case=synthetic_case,
        name="Real Name — Confidential (Synthetic)",
        alias="Witness X",
        role=WitnessRole.EYEWITNESS,
        is_protected=True,
        registered_by=prosecution_user,
    )


@pytest.fixture
def two_statements(db, witness):
    """Two statements for the same witness with a deliberate inconsistency."""
    from apps.witnesses.models import WitnessStatement, ExaminationType
    s1 = WitnessStatement.objects.create(
        witness=witness,
        examination_type=ExaminationType.SECTION_161,
        version_number=1,
        statement_date="2024-03-14",
        recorded_by="SI Prakash Kumar (Synthetic)",
        statement_text=(
            "I was standing near the pan shop at about 9:30 PM on 14 March 2024. "
            "I heard a woman shout for help. "
            "I turned and saw a man in a red shirt running away. "
            "The woman was sitting on the ground near the corner of Bank Street. "
            "I did not see the accused's face clearly."
        ),
    )
    s2 = WitnessStatement.objects.create(
        witness=witness,
        examination_type=ExaminationType.EXAMINATION_IN_CHIEF,
        version_number=1,
        statement_date="2024-06-10",
        recorded_by="Adv. Sunita Rao (Synthetic)",
        statement_text=(
            "I was at my friend's shop near Bank Street at about 9:00 PM on 14 March 2024. "
            "I heard a lady scream. "
            "I turned and saw a man in a blue jacket running away. "
            "The lady was sitting on the footpath near the lamppost. "
            "I saw the accused's face clearly under the street light."
        ),
    )
    return s1, s2


# ── Witness CRUD ──────────────────────────────────────────────────────

@pytest.mark.django_db
class TestWitnessRegistration:
    def test_prosecution_can_register_witness(self, prosecution_client, synthetic_case):
        response = prosecution_client.post("/api/witnesses/", {
            "case":                 str(synthetic_case.id),
            "name":                 "Test Witness Alpha (Synthetic)",
            "age":                  40,
            "role":                 "EYEWITNESS",
            "party_alignment":      "PROSECUTION",
            "relationship_to_case": "Saw the alleged incident.",
            "is_protected":         False,
        }, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data["name"] == "Test Witness Alpha (Synthetic)"
        assert "id" in data

    def test_unauthenticated_cannot_register(self, anon_client, synthetic_case):
        response = anon_client.post("/api/witnesses/", {
            "case": str(synthetic_case.id),
            "name": "Should Fail",
        }, format="json")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_witness_detail_returned_on_create(self, prosecution_client, synthetic_case):
        response = prosecution_client.post("/api/witnesses/", {
            "case":            str(synthetic_case.id),
            "name":            "Detail Test Witness (Synthetic)",
            "role":            "EXPERT",
            "party_alignment": "PROSECUTION",
            "is_protected":    False,
        }, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert "role" in data
        assert "party_alignment" in data


@pytest.mark.django_db
class TestWitnessListing:
    def test_list_witnesses_for_case(self, prosecution_client, synthetic_case, witness):
        response = prosecution_client.get(f"/api/witnesses/?case={synthetic_case.id}")
        assert response.status_code == status.HTTP_200_OK
        results = response.json().get("results", response.json())
        ids = [r["id"] for r in (results if isinstance(results, list) else [])]
        assert str(witness.id) in ids

    def test_filter_by_role(self, prosecution_client, synthetic_case, witness):
        response = prosecution_client.get(
            f"/api/witnesses/?case={synthetic_case.id}&role=EYEWITNESS"
        )
        assert response.status_code == status.HTTP_200_OK
        results = response.json().get("results", response.json())
        roles = [r["role"] for r in (results if isinstance(results, list) else [])]
        assert all(r == "EYEWITNESS" for r in roles)

    def test_filter_by_party(self, prosecution_client, synthetic_case, witness):
        response = prosecution_client.get(
            f"/api/witnesses/?case={synthetic_case.id}&party=PROSECUTION"
        )
        results = response.json().get("results", response.json())
        alignments = [r["party_alignment"] for r in (results if isinstance(results, list) else [])]
        assert all(a == "PROSECUTION" for a in alignments)

    def test_witness_detail_view(self, prosecution_client, witness):
        response = prosecution_client.get(f"/api/witnesses/{witness.id}/")
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["name"] == witness.name


# ── Protected witness masking ─────────────────────────────────────────

@pytest.mark.django_db
class TestProtectedWitnessMasking:
    def test_prosecution_cannot_see_protected_name(self, prosecution_client, synthetic_case,
                                                    protected_witness):
        response = prosecution_client.get(
            f"/api/witnesses/?case={synthetic_case.id}"
        )
        results = response.json().get("results", response.json())
        for r in (results if isinstance(results, list) else []):
            if r["id"] == str(protected_witness.id):
                assert r["name"] != "Real Name — Confidential (Synthetic)", (
                    "Protected witness real name must not be visible to non-reviewer."
                )

    def test_reviewer_can_see_protected_name(self, reviewer_client, synthetic_case,
                                              protected_witness):
        response = reviewer_client.get(f"/api/witnesses/{protected_witness.id}/")
        assert response.status_code == status.HTTP_200_OK
        # Reviewer should see the real name
        assert response.json()["name"] == "Real Name — Confidential (Synthetic)"

    def test_admin_can_see_protected_name(self, admin_client, protected_witness):
        response = admin_client.get(f"/api/witnesses/{protected_witness.id}/")
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["name"] == "Real Name — Confidential (Synthetic)"


# ── Statement management ──────────────────────────────────────────────

@pytest.mark.django_db
class TestWitnessStatements:
    def test_add_statement(self, prosecution_client, witness):
        response = prosecution_client.post(
            f"/api/witnesses/{witness.id}/statements/",
            {
                "witness":          str(witness.id),
                "examination_type": "SECTION_161",
                "statement_date":   "2024-03-14",
                "recorded_by":      "SI Prakash Kumar (Synthetic)",
                "statement_text":   "I was near Bank Street at 9:30 PM on 14 March 2024.",
            },
            format="json",
        )
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data["examination_type"] == "SECTION_161"
        assert data["version_number"] == 1

    def test_version_incremented_for_same_type(self, prosecution_client, witness):
        payload = {
            "witness":          str(witness.id),
            "examination_type": "CROSS_EXAMINATION",
            "statement_date":   "2024-07-01",
            "recorded_by":      "Adv. Defence Counsel (Synthetic)",
            "statement_text":   "First cross-examination statement.",
        }
        prosecution_client.post(f"/api/witnesses/{witness.id}/statements/", payload, format="json")
        payload["statement_text"] = "Second cross-examination statement."
        response = prosecution_client.post(f"/api/witnesses/{witness.id}/statements/", payload, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["version_number"] == 2

    def test_list_statements(self, prosecution_client, witness, two_statements):
        response = prosecution_client.get(f"/api/witnesses/{witness.id}/statements/")
        assert response.status_code == status.HTTP_200_OK
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        assert len(results) == 2

    def test_statement_has_ai_observations_label(self, prosecution_client, witness, two_statements):
        """Every statement must carry the AI-observations label."""
        response = prosecution_client.get(f"/api/witnesses/{witness.id}/statements/")
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        for stmt in results:
            assert "ai_observations_label" in stmt
            label = stmt["ai_observations_label"]
            assert "AI-GENERATED" in label
            assert "credibility" in label.lower()

    def test_court_finding_field_present(self, prosecution_client, witness, two_statements):
        s1, _ = two_statements
        response = prosecution_client.get(f"/api/witnesses/{witness.id}/statements/{s1.id}/")
        assert response.status_code == status.HTTP_200_OK
        assert "court_finding" in response.json()


# ── Inconsistency detection ───────────────────────────────────────────

@pytest.mark.django_db
class TestInconsistencyDetection:
    def test_detect_requires_two_statements(self, prosecution_client, witness):
        # Zero statements — should return message, not crash
        response = prosecution_client.post(
            f"/api/witnesses/{witness.id}/detect-inconsistencies/"
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["inconsistencies_found"] == 0

    def test_detect_finds_inconsistencies(self, prosecution_client, witness, two_statements):
        response = prosecution_client.post(
            f"/api/witnesses/{witness.id}/detect-inconsistencies/"
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "new_inconsistencies" in data
        assert "total_inconsistencies" in data
        assert data["total_inconsistencies"] >= 1

    def test_detect_result_has_note(self, prosecution_client, witness, two_statements):
        response = prosecution_client.post(
            f"/api/witnesses/{witness.id}/detect-inconsistencies/"
        )
        data = response.json()
        assert "note" in data
        assert "AI-generated" in data["note"]

    def test_list_inconsistencies(self, prosecution_client, witness, two_statements):
        prosecution_client.post(f"/api/witnesses/{witness.id}/detect-inconsistencies/")
        response = prosecution_client.get(f"/api/witnesses/{witness.id}/inconsistencies/")
        assert response.status_code == status.HTTP_200_OK
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        assert len(results) >= 1

    def test_inconsistency_has_ai_label(self, prosecution_client, witness, two_statements):
        prosecution_client.post(f"/api/witnesses/{witness.id}/detect-inconsistencies/")
        response = prosecution_client.get(f"/api/witnesses/{witness.id}/inconsistencies/")
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        for inc in results:
            assert "ai_label" in inc
            assert "AI-GENERATED" in inc["ai_label"]
            assert "finding of fact" in inc["ai_label"].lower()

    def test_detect_idempotent_no_duplicate_flags(self, prosecution_client, witness, two_statements):
        """Running detection twice should not create duplicate inconsistency records."""
        prosecution_client.post(f"/api/witnesses/{witness.id}/detect-inconsistencies/")
        prosecution_client.post(f"/api/witnesses/{witness.id}/detect-inconsistencies/")
        response = prosecution_client.get(f"/api/witnesses/{witness.id}/inconsistencies/")
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        # Count unique (passage_a, passage_b) pairs — should have no exact duplicates
        pairs = [(r["passage_a"], r["passage_b"]) for r in results]
        assert len(pairs) == len(set(pairs)), "Duplicate inconsistency records found."


# ── Inconsistency resolution ──────────────────────────────────────────

@pytest.mark.django_db
class TestInconsistencyResolution:
    @pytest.fixture
    def flagged_inconsistency(self, db, witness, two_statements, prosecution_client):
        prosecution_client.post(f"/api/witnesses/{witness.id}/detect-inconsistencies/")
        from apps.witnesses.models import StatementInconsistency
        return StatementInconsistency.objects.filter(witness=witness).first()

    def test_reviewer_can_resolve(self, reviewer_client, flagged_inconsistency):
        if flagged_inconsistency is None:
            pytest.skip("No inconsistency found — detection returned zero results.")
        response = reviewer_client.post(
            f"/api/witnesses/inconsistencies/{flagged_inconsistency.id}/resolve/",
            {"resolution": "IMMATERIAL", "resolution_note": "Difference in estimated times only."},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["resolution"] == "IMMATERIAL"

    def test_non_reviewer_cannot_resolve(self, prosecution_client, flagged_inconsistency):
        if flagged_inconsistency is None:
            pytest.skip("No inconsistency found — detection returned zero results.")
        response = prosecution_client.post(
            f"/api/witnesses/inconsistencies/{flagged_inconsistency.id}/resolve/",
            {"resolution": "MATERIAL"},
            format="json",
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_invalid_resolution_rejected(self, reviewer_client, flagged_inconsistency):
        if flagged_inconsistency is None:
            pytest.skip("No inconsistency found — detection returned zero results.")
        response = reviewer_client.post(
            f"/api/witnesses/inconsistencies/{flagged_inconsistency.id}/resolve/",
            {"resolution": "FABRICATED"},
            format="json",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST


# ── Inconsistency detector unit tests ────────────────────────────────

class TestInconsistencyDetectorUnit:
    """Pure Python — no Django DB needed."""

    STMT_A = (
        "I was standing near the pan shop at about 9:30 PM on 14 March 2024. "
        "I heard a woman shout for help. "
        "I turned and saw a man in a red shirt running away. "
        "The woman was sitting on the ground near the corner of Bank Street. "
        "I did not see the accused's face clearly."
    )

    STMT_B = (
        "I was at my friend's shop near Bank Street at about 9:00 PM on 14 March 2024. "
        "I heard a lady scream. "
        "I turned and saw a man in a blue jacket running away. "
        "The lady was sitting on the footpath near the lamppost. "
        "I saw the accused's face clearly under the street light."
    )

    def test_returns_list(self):
        from ai.extraction.inconsistency_detector import detect_inconsistencies
        result = detect_inconsistencies(self.STMT_A, self.STMT_B)
        assert isinstance(result, list)

    def test_finds_at_least_one_inconsistency(self):
        from ai.extraction.inconsistency_detector import detect_inconsistencies
        result = detect_inconsistencies(self.STMT_A, self.STMT_B)
        assert len(result) >= 1, "Expected at least one inconsistency for the test statements."

    def test_result_has_required_keys(self):
        from ai.extraction.inconsistency_detector import detect_inconsistencies
        result = detect_inconsistencies(self.STMT_A, self.STMT_B)
        for finding in result:
            for key in ("passage_a", "passage_b", "explanation", "severity", "model"):
                assert key in finding, f"Missing key '{key}' in finding: {finding}"

    def test_severity_values_valid(self):
        from ai.extraction.inconsistency_detector import detect_inconsistencies
        result = detect_inconsistencies(self.STMT_A, self.STMT_B)
        for finding in result:
            assert finding["severity"] in ("LOW", "MEDIUM", "HIGH"), (
                f"Invalid severity: {finding['severity']}"
            )

    def test_explanation_is_non_accusatory(self):
        from ai.extraction.inconsistency_detector import detect_inconsistencies
        result = detect_inconsistencies(self.STMT_A, self.STMT_B)
        for finding in result:
            expl = finding["explanation"].lower()
            # Must never accuse the witness of lying
            for bad_word in ("lying", "lied", "dishonest", "false", "fabricat"):
                assert bad_word not in expl, (
                    f"Explanation uses accusatory language '{bad_word}': {finding['explanation']}"
                )
            # Must mention human review
            assert "human" in expl or "reviewer" in expl, (
                "Explanation must mention human review."
            )

    def test_explanation_labelled_ai_generated(self):
        from ai.extraction.inconsistency_detector import detect_inconsistencies
        result = detect_inconsistencies(self.STMT_A, self.STMT_B)
        for finding in result:
            assert "AI-generated" in finding["explanation"] or "ai-generated" in finding["explanation"].lower()

    def test_identical_texts_return_no_findings(self):
        from ai.extraction.inconsistency_detector import detect_inconsistencies
        same = "The accused was apprehended at the scene. The property was recovered."
        result = detect_inconsistencies(same, same)
        assert result == [], f"Expected no findings for identical texts, got: {result}"

    def test_empty_inputs_return_empty(self):
        from ai.extraction.inconsistency_detector import detect_inconsistencies
        assert detect_inconsistencies("", self.STMT_B) == []
        assert detect_inconsistencies(self.STMT_A, "") == []
        assert detect_inconsistencies("", "") == []

    def test_max_findings_respected(self):
        from ai.extraction.inconsistency_detector import detect_inconsistencies
        # Build two long, completely different statements
        a = " ".join([f"Sentence alpha number {i} about fact X." for i in range(50)])
        b = " ".join([f"Sentence beta number {i} about fact Y." for i in range(50)])
        result = detect_inconsistencies(a, b, max_findings=5)
        assert len(result) <= 5

    def test_compare_summary_structure(self):
        from ai.extraction.inconsistency_detector import compare_statements_summary
        summary = compare_statements_summary(self.STMT_A, self.STMT_B)
        for key in ("total_findings", "high", "medium", "low", "findings", "note"):
            assert key in summary, f"Missing key '{key}' in summary."
        assert summary["high"] + summary["medium"] + summary["low"] == summary["total_findings"]
        assert "AI-generated" in summary["note"]

    def test_model_field_is_diff_detector(self):
        from ai.extraction.inconsistency_detector import detect_inconsistencies
        result = detect_inconsistencies(self.STMT_A, self.STMT_B)
        for finding in result:
            assert finding["model"] == "diff_detector"
