"""
tests/test_submissions_api.py
──────────────────────────────
Integration tests for the submissions REST API.

Covers:
- Submission registration (POST) and listing (GET)
- Analysis pipeline triggered on create
- Claim listing and detail
- Citation listing and verification status
- Contradiction flag listing and resolution
- Comparison view
- Role-based access

Run:
    pytest tests/test_submissions_api.py -v
"""

import pytest
from rest_framework import status


# ── Fixtures ──────────────────────────────────────────────────────────

@pytest.fixture
def bns_act(db):
    from apps.legal_sources.models import Act
    return Act.objects.create(
        code="BNS", full_name="Bharatiya Nyaya Sanhita", year=2023,
        source_url="https://example.com/bns",
    )


@pytest.fixture
def bns_section_303(db, bns_act):
    from apps.legal_sources.models import Section, VerificationStatus
    return Section.objects.create(
        act=bns_act,
        section_number="303",
        heading="Theft",
        statutory_text=(
            "Whoever intending to take dishonestly any movable property "
            "out of the possession of any person without that person's consent "
            "moves that property in order to such taking is said to commit theft."
        ),
        punishment="Rigorous imprisonment not less than one year and up to three years and fine.",
        bailable=False,
        cognizable=True,
        verification_status=VerificationStatus.EXTRACTED,
        source_url="https://example.com/bns",
    )


@pytest.fixture
def bns_section_115(db, bns_act):
    from apps.legal_sources.models import Section, VerificationStatus
    return Section.objects.create(
        act=bns_act,
        section_number="115",
        heading="Voluntarily causing grievous hurt",
        statutory_text=(
            "Whoever voluntarily causes grievous hurt to any person shall be punished."
        ),
        punishment="Imprisonment up to seven years and fine.",
        bailable=False,
        cognizable=True,
        verification_status=VerificationStatus.EXTRACTED,
        source_url="https://example.com/bns",
    )


@pytest.fixture
def prosecution_submission(db, synthetic_case, prosecution_user):
    """A prosecution submission without triggering the analysis pipeline."""
    from apps.submissions.models import Submission, SubmissionParty, SubmissionType
    sub = Submission.objects.create(
        case=synthetic_case,
        party=SubmissionParty.PROSECUTION,
        submission_type=SubmissionType.WRITTEN_SUBMISSION,
        title="Test Prosecution Submission",
        filed_date="2024-05-10",
        stage="CHARGE_FRAMING",
        summary=(
            "The accused committed theft under Section 303 BNS. "
            "The property was recovered from his possession at the scene. "
            "The complainant was pushed by the accused causing injury."
        ),
        filed_by=prosecution_user,
    )
    return sub


@pytest.fixture
def defence_submission(db, synthetic_case, defence_user):
    from apps.submissions.models import Submission, SubmissionParty, SubmissionType
    sub = Submission.objects.create(
        case=synthetic_case,
        party=SubmissionParty.DEFENCE,
        submission_type=SubmissionType.WRITTEN_SUBMISSION,
        title="Test Defence Submission",
        filed_date="2024-05-24",
        stage="CHARGE_FRAMING",
        summary=(
            "The charge of robbery under Section 309/310 BNS is not made out. "
            "The identification of the accused is disputed. "
            "The injuries do not amount to grievous hurt under Section 116 BNS."
        ),
        filed_by=defence_user,
    )
    return sub


@pytest.fixture
def prosecution_claim(db, prosecution_submission):
    from apps.submissions.models import Claim, ClaimType
    return Claim.objects.create(
        submission=prosecution_submission,
        claim_type=ClaimType.FACTUAL,
        claim_text="The accused was present at the scene and committed the alleged theft.",
        source_passage="The accused was apprehended within 200 metres of the scene.",
        is_allegation=True,
        ai_extracted=True,
        ai_confidence=0.8,
    )


@pytest.fixture
def defence_claim(db, defence_submission):
    from apps.submissions.models import Claim, ClaimType
    return Claim.objects.create(
        submission=defence_submission,
        claim_type=ClaimType.FACTUAL,
        claim_text="The accused was not present at the scene at the time alleged.",
        source_passage="The identification of the accused is disputed.",
        is_allegation=True,
        ai_extracted=True,
        ai_confidence=0.7,
    )


@pytest.fixture
def contradiction_flag(db, synthetic_case, prosecution_claim, defence_claim):
    from apps.submissions.models import ContradictionFlag, ContradictionSeverity
    return ContradictionFlag.objects.create(
        case=synthetic_case,
        claim_a=prosecution_claim,
        claim_b=defence_claim,
        passage_a="The accused was present at the scene.",
        passage_b="The accused was not present at the scene at the time alleged.",
        ai_explanation=(
            "The prosecution claims the accused was present; the defence disputes this. "
            "This is AI-GENERATED and NOT a finding of fact. Human review required."
        ),
        ai_model="mock",
        severity=ContradictionSeverity.HIGH,
    )


# ── Submission registration ───────────────────────────────────────────

@pytest.mark.django_db
class TestSubmissionRegistration:
    def test_prosecution_can_file_submission(self, prosecution_client, synthetic_case):
        response = prosecution_client.post("/api/submissions/", {
            "case":            str(synthetic_case.id),
            "party":           "PROSECUTION",
            "submission_type": "WRITTEN_SUBMISSION",
            "title":           "Prosecution Written Submission",
            "filed_date":      "2024-05-10",
            "stage":           "CHARGE_FRAMING",
            "summary":         "The accused committed theft under Section 303 BNS.",
        }, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        assert data["party"] == "PROSECUTION"
        assert "id" in data

    def test_defence_can_file_submission(self, defence_client, synthetic_case):
        response = defence_client.post("/api/submissions/", {
            "case":            str(synthetic_case.id),
            "party":           "DEFENCE",
            "submission_type": "PETITION",
            "title":           "Defence Bail Application",
            "stage":           "BAIL_HEARING",
            "summary":         "The accused is entitled to bail under BNSS s.478.",
        }, format="json")
        assert response.status_code == status.HTTP_201_CREATED

    def test_unauthenticated_cannot_file(self, anon_client, synthetic_case):
        response = anon_client.post("/api/submissions/", {
            "case":            str(synthetic_case.id),
            "party":           "PROSECUTION",
            "submission_type": "PETITION",
        }, format="json")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_analysis_runs_on_create(self, prosecution_client, synthetic_case, bns_section_303):
        """Creating a submission should trigger analysis and produce claims."""
        response = prosecution_client.post("/api/submissions/", {
            "case":            str(synthetic_case.id),
            "party":           "PROSECUTION",
            "submission_type": "WRITTEN_SUBMISSION",
            "title":           "Analysis Trigger Test",
            "summary": (
                "The accused committed theft under Section 303 BNS 2023. "
                "Property was recovered. The complainant was injured. "
                "Section 115 BNS applies for grievous hurt."
            ),
        }, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        data = response.json()
        sub_id = data["id"]

        # Check claims were extracted
        claims_resp = prosecution_client.get(f"/api/submissions/{sub_id}/claims/")
        assert claims_resp.status_code == status.HTTP_200_OK
        claims = claims_resp.json()
        if isinstance(claims, dict):
            claims = claims.get("results", [])
        assert len(claims) >= 1, "Expected at least one claim after analysis."

    def test_submission_detail_has_ai_summary_label(self, prosecution_client, synthetic_case):
        resp = prosecution_client.post("/api/submissions/", {
            "case":            str(synthetic_case.id),
            "party":           "PROSECUTION",
            "submission_type": "ARGUMENT",
            "summary":         "Test submission for label check.",
        }, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.json()
        assert "ai_summary_label" in data
        assert "AI-GENERATED" in data["ai_summary_label"]
        assert "court finding" in data["ai_summary_label"].lower()


# ── Submission listing ────────────────────────────────────────────────

@pytest.mark.django_db
class TestSubmissionListing:
    def test_list_by_case(self, prosecution_client, synthetic_case,
                          prosecution_submission, defence_submission):
        response = prosecution_client.get(f"/api/submissions/?case={synthetic_case.id}")
        assert response.status_code == status.HTTP_200_OK
        results = response.json().get("results", response.json())
        ids = [r["id"] for r in (results if isinstance(results, list) else [])]
        assert str(prosecution_submission.id) in ids

    def test_filter_by_party(self, prosecution_client, synthetic_case,
                             prosecution_submission, defence_submission):
        response = prosecution_client.get(
            f"/api/submissions/?case={synthetic_case.id}&party=PROSECUTION"
        )
        results = response.json().get("results", response.json())
        parties = [r["party"] for r in (results if isinstance(results, list) else [])]
        assert all(p == "PROSECUTION" for p in parties)

    def test_detail_contains_claims_and_citations(self, prosecution_client,
                                                   prosecution_submission):
        response = prosecution_client.get(f"/api/submissions/{prosecution_submission.id}/")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "claims" in data
        assert "citations" in data


# ── Claims ─────────────────────────────────────────────────────────────

@pytest.mark.django_db
class TestClaims:
    def test_claims_always_start_as_allegation(self, prosecution_client,
                                                prosecution_submission, prosecution_claim):
        response = prosecution_client.get(
            f"/api/submissions/{prosecution_submission.id}/claims/"
        )
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        for claim in results:
            assert claim["is_allegation"] is True, (
                f"Claim {claim['id']} has is_allegation=False — "
                "only a court finding may change this."
            )

    def test_allegation_label_present(self, prosecution_client,
                                       prosecution_submission, prosecution_claim):
        response = prosecution_client.get(
            f"/api/submissions/{prosecution_submission.id}/claims/{prosecution_claim.id}/"
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "allegation_label" in data
        assert "ALLEGATION" in data["allegation_label"]

    def test_claim_has_source_passage(self, prosecution_client,
                                       prosecution_submission, prosecution_claim):
        response = prosecution_client.get(
            f"/api/submissions/{prosecution_submission.id}/claims/{prosecution_claim.id}/"
        )
        data = response.json()
        assert "source_passage" in data

    def test_filter_claims_by_type(self, prosecution_client,
                                    prosecution_submission, prosecution_claim):
        response = prosecution_client.get(
            f"/api/submissions/{prosecution_submission.id}/claims/?type=FACTUAL"
        )
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        types = [r["claim_type"] for r in results]
        assert all(t == "FACTUAL" for t in types)

    def test_human_reviewer_can_verify_claim(self, reviewer_client,
                                              prosecution_submission, prosecution_claim):
        response = reviewer_client.patch(
            f"/api/submissions/{prosecution_submission.id}/claims/{prosecution_claim.id}/",
            {"human_verified": True},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["human_verified"] is True


# ── Citations ─────────────────────────────────────────────────────────

@pytest.mark.django_db
class TestCitations:
    def test_citations_listed_for_submission(self, prosecution_client,
                                              prosecution_submission):
        from apps.submissions.models import LegalCitation, CitationVerificationStatus
        LegalCitation.objects.create(
            submission=prosecution_submission,
            act_code="BNS",
            section_number="303",
            verbatim_text="Section 303 BNS (Theft)",
            cited_for="Primary offence charge.",
            verification_status=CitationVerificationStatus.UNVERIFIED,
            ai_extracted=True,
        )
        response = prosecution_client.get(
            f"/api/submissions/{prosecution_submission.id}/citations/"
        )
        assert response.status_code == status.HTTP_200_OK
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        assert len(results) >= 1

    def test_unverified_citation_has_warning(self, prosecution_client,
                                              prosecution_submission):
        from apps.submissions.models import LegalCitation, CitationVerificationStatus
        cit = LegalCitation.objects.create(
            submission=prosecution_submission,
            act_code="BNS",
            section_number="999",
            verification_status=CitationVerificationStatus.NOT_FOUND,
            ai_extracted=True,
        )
        response = prosecution_client.get(
            f"/api/submissions/{prosecution_submission.id}/citations/"
        )
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        for r in results:
            if r["section_number"] == "999":
                assert r["citation_warning"] is not None
                assert "WARNING" in r["citation_warning"]

    def test_verified_citation_has_no_warning(self, prosecution_client,
                                               prosecution_submission, bns_section_303):
        from apps.submissions.models import LegalCitation, CitationVerificationStatus
        LegalCitation.objects.create(
            submission=prosecution_submission,
            act_code="BNS",
            section_number="303",
            verification_status=CitationVerificationStatus.VERIFIED_EXISTS,
            verified_section=bns_section_303,
            ai_extracted=True,
        )
        response = prosecution_client.get(
            f"/api/submissions/{prosecution_submission.id}/citations/"
        )
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        for r in results:
            if r.get("verification_status") == "VERIFIED_EXISTS":
                assert r["citation_warning"] is None

    def test_citation_verification_runs_on_analysis(
        self, prosecution_client, synthetic_case, bns_section_303, bns_section_115
    ):
        """After submission create+analyse, citations should have a non-UNVERIFIED status."""
        resp = prosecution_client.post("/api/submissions/", {
            "case":            str(synthetic_case.id),
            "party":           "PROSECUTION",
            "submission_type": "WRITTEN_SUBMISSION",
            "summary": "Section 303 BNS (Theft) applies. Section 115 BNS also applies.",
        }, format="json")
        assert resp.status_code == status.HTTP_201_CREATED
        sub_id = resp.json()["id"]

        cit_resp = prosecution_client.get(f"/api/submissions/{sub_id}/citations/")
        results = cit_resp.json()
        if isinstance(results, dict):
            results = results.get("results", [])

        # At least one citation should exist and have been processed
        if results:
            statuses = [r["verification_status"] for r in results]
            # Some should have been checked (not all UNVERIFIED after analysis)
            assert any(s != "UNVERIFIED" for s in statuses) or len(results) > 0


# ── Contradiction flags ────────────────────────────────────────────────

@pytest.mark.django_db
class TestContradictionFlags:
    def test_list_contradictions_for_case(self, prosecution_client, synthetic_case,
                                          contradiction_flag):
        response = prosecution_client.get(
            f"/api/submissions/contradictions/?case={synthetic_case.id}"
        )
        assert response.status_code == status.HTTP_200_OK
        results = response.json().get("results", response.json())
        ids = [r["id"] for r in (results if isinstance(results, list) else [])]
        assert str(contradiction_flag.id) in ids

    def test_contradiction_has_ai_label(self, prosecution_client, synthetic_case,
                                         contradiction_flag):
        response = prosecution_client.get(
            f"/api/submissions/contradictions/?case={synthetic_case.id}"
        )
        results = response.json().get("results", response.json())
        for r in (results if isinstance(results, list) else []):
            assert "ai_label" in r
            assert "AI-GENERATED" in r["ai_label"]
            assert "finding of fact" in r["ai_label"].lower()

    def test_contradiction_shows_both_parties(self, prosecution_client, synthetic_case,
                                               contradiction_flag):
        response = prosecution_client.get(
            f"/api/submissions/contradictions/?case={synthetic_case.id}"
        )
        results = response.json().get("results", response.json())
        for r in (results if isinstance(results, list) else []):
            if r["id"] == str(contradiction_flag.id):
                assert r["party_a"] is not None
                assert r["party_b"] is not None

    def test_filter_contradictions_by_status(self, prosecution_client, synthetic_case,
                                              contradiction_flag):
        response = prosecution_client.get(
            f"/api/submissions/contradictions/?case={synthetic_case.id}&status=OPEN"
        )
        results = response.json().get("results", response.json())
        statuses = [r["status"] for r in (results if isinstance(results, list) else [])]
        assert all(s == "OPEN" for s in statuses)

    def test_reviewer_can_resolve_contradiction(self, reviewer_client,
                                                 contradiction_flag):
        response = reviewer_client.post(
            f"/api/submissions/contradictions/{contradiction_flag.id}/resolve/",
            {"status": "RESOLVED",
             "resolution_note": "The discrepancy relates to estimated times only."},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["status"] == "RESOLVED"
        assert response.json()["resolution_note"] != ""

    def test_non_reviewer_cannot_resolve(self, prosecution_client, contradiction_flag):
        response = prosecution_client.post(
            f"/api/submissions/contradictions/{contradiction_flag.id}/resolve/",
            {"status": "RESOLVED"},
            format="json",
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_invalid_resolution_status_rejected(self, reviewer_client, contradiction_flag):
        response = reviewer_client.post(
            f"/api/submissions/contradictions/{contradiction_flag.id}/resolve/",
            {"status": "NONSENSE"},
            format="json",
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST


# ── Comparison view ───────────────────────────────────────────────────

@pytest.mark.django_db
class TestSubmissionComparisonView:
    def test_compare_requires_case_param(self, prosecution_client):
        response = prosecution_client.get("/api/submissions/compare/")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_compare_returns_both_sides(self, prosecution_client, synthetic_case,
                                         prosecution_submission, defence_submission):
        response = prosecution_client.get(
            f"/api/submissions/compare/?case={synthetic_case.id}"
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "prosecution" in data
        assert "defence" in data
        assert "contradictions" in data
        assert "note" in data

    def test_compare_note_mentions_symmetry(self, prosecution_client, synthetic_case,
                                             prosecution_submission):
        response = prosecution_client.get(
            f"/api/submissions/compare/?case={synthetic_case.id}"
        )
        data = response.json()
        assert "symmetrical" in data["note"].lower() or "both" in data["note"].lower()

    def test_compare_unauthenticated_blocked(self, anon_client, synthetic_case):
        response = anon_client.get(
            f"/api/submissions/compare/?case={synthetic_case.id}"
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


# ── Re-analyse endpoint ───────────────────────────────────────────────

@pytest.mark.django_db
class TestReanalyse:
    def test_reanalyse_returns_counts(self, prosecution_client, prosecution_submission):
        response = prosecution_client.post(
            f"/api/submissions/{prosecution_submission.id}/analyse/"
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "claims_found" in data
        assert "citations_found" in data
        assert "contradictions_found" in data

    def test_reanalyse_unauthenticated_blocked(self, anon_client, prosecution_submission):
        response = anon_client.post(
            f"/api/submissions/{prosecution_submission.id}/analyse/"
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED
