"""
tests/test_legal_sources_api.py
────────────────────────────────
Integration tests for the legal_sources REST API.

Run:
    pytest tests/test_legal_sources_api.py -v
"""

import pytest
from rest_framework import status


# ── Fixtures ─────────────────────────────────────────────────────────

@pytest.fixture
def loaded_acts(db):
    """Load BNS, BNSS, BSA acts into the test DB."""
    from apps.legal_sources.models import Act
    bns  = Act.objects.create(code="BNS",  full_name="Bharatiya Nyaya Sanhita",            year=2023, source_url="https://example.com/bns")
    bnss = Act.objects.create(code="BNSS", full_name="Bharatiya Nagarik Suraksha Sanhita", year=2023, source_url="https://example.com/bnss")
    bsa  = Act.objects.create(code="BSA",  full_name="Bharatiya Sakshya Adhiniyam",         year=2023, source_url="https://example.com/bsa")
    return {"BNS": bns, "BNSS": bnss, "BSA": bsa}


@pytest.fixture
def loaded_sections(db, loaded_acts):
    """Load a set of BNS sections for testing."""
    from apps.legal_sources.models import Section, VerificationStatus
    sections = []
    data = [
        ("303", "Theft",
         "Whoever intending to take dishonestly any movable property commits theft.",
         "Rigorous imprisonment not less than one year up to three years and fine.",
         False, True),
        ("115", "Voluntarily causing grievous hurt",
         "Whoever voluntarily causes grievous hurt shall be punished.",
         "Imprisonment up to seven years and fine.",
         False, True),
        ("100", "Murder",
         "Culpable homicide is murder if done with intention of causing death.",
         "Death or imprisonment for life and fine.",
         False, True),
        ("114", "Voluntarily causing hurt",
         "Whoever voluntarily causes hurt shall be punished.",
         "Imprisonment up to one year or fine.",
         True, True),
    ]
    for num, heading, text, punishment, bailable, cognizable in data:
        s = Section.objects.create(
            act=loaded_acts["BNS"],
            section_number=num,
            heading=heading,
            statutory_text=text,
            punishment=punishment,
            bailable=bailable,
            cognizable=cognizable,
            verification_status=VerificationStatus.EXTRACTED,
            source_url="https://example.com/bns",
        )
        sections.append(s)
    return sections


# ── Act endpoints ─────────────────────────────────────────────────────

@pytest.mark.django_db
class TestActEndpoints:
    def test_list_acts(self, prosecution_client, loaded_acts):
        response = prosecution_client.get("/api/legal-sources/acts/")
        assert response.status_code == status.HTTP_200_OK
        results = response.json().get("results", response.json())
        codes = {r["code"] for r in (results if isinstance(results, list) else [])}
        assert "BNS"  in codes
        assert "BNSS" in codes
        assert "BSA"  in codes

    def test_act_detail(self, prosecution_client, loaded_acts):
        bns_id = loaded_acts["BNS"].id
        response = prosecution_client.get(f"/api/legal-sources/acts/{bns_id}/")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["code"] == "BNS"
        assert data["year"] == 2023
        assert "section_count" in data

    def test_unauthenticated_cannot_list_acts(self, anon_client, loaded_acts):
        response = anon_client.get("/api/legal-sources/acts/")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


# ── Section endpoints ─────────────────────────────────────────────────

@pytest.mark.django_db
class TestSectionEndpoints:
    def test_list_all_sections(self, prosecution_client, loaded_sections):
        response = prosecution_client.get("/api/legal-sources/sections/")
        assert response.status_code == status.HTTP_200_OK
        results = response.json()
        count = results.get("count", len(results.get("results", [])))
        assert count >= 4

    def test_filter_by_act(self, prosecution_client, loaded_sections):
        response = prosecution_client.get("/api/legal-sources/sections/?act=BNS")
        assert response.status_code == status.HTTP_200_OK
        results = response.json().get("results", [])
        for s in results:
            assert s["act_code"] == "BNS"

    def test_search_by_heading(self, prosecution_client, loaded_sections):
        response = prosecution_client.get("/api/legal-sources/sections/?search=theft")
        assert response.status_code == status.HTTP_200_OK
        results = response.json().get("results", [])
        headings = [r["heading"].lower() for r in results]
        assert any("theft" in h for h in headings)

    def test_section_detail_contains_statutory_text(self, prosecution_client, loaded_sections):
        section_id = loaded_sections[0].id
        response = prosecution_client.get(f"/api/legal-sources/sections/{section_id}/")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "statutory_text" in data
        assert len(data["statutory_text"]) > 0

    def test_section_detail_has_ai_label(self, prosecution_client, loaded_sections):
        """plain_explanation must carry a clear AI-generated label."""
        section_id = loaded_sections[0].id
        response = prosecution_client.get(f"/api/legal-sources/sections/{section_id}/")
        data = response.json()
        assert "plain_explanation_label" in data
        assert "AI-GENERATED" in data["plain_explanation_label"]

    def test_section_detail_has_full_reference(self, prosecution_client, loaded_sections):
        section_id = loaded_sections[0].id
        response = prosecution_client.get(f"/api/legal-sources/sections/{section_id}/")
        assert "full_reference" in response.json()

    def test_verification_status_present(self, prosecution_client, loaded_sections):
        """Every section listing must expose verification_status."""
        response = prosecution_client.get("/api/legal-sources/sections/")
        results = response.json().get("results", [])
        for s in results:
            assert "verification_status" in s

    def test_nonexistent_section_returns_404(self, prosecution_client, loaded_sections):
        response = prosecution_client.get("/api/legal-sources/sections/999999/")
        assert response.status_code == status.HTTP_404_NOT_FOUND


# ── Stats endpoint ────────────────────────────────────────────────────

@pytest.mark.django_db
class TestStatsEndpoint:
    def test_stats_returns_counts(self, prosecution_client, loaded_sections):
        response = prosecution_client.get("/api/legal-sources/stats/")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["acts"] >= 1
        assert data["sections"]["total"] >= 4

    def test_stats_unauthenticated(self, anon_client):
        response = anon_client.get("/api/legal-sources/stats/")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


# ── Legal search endpoint ─────────────────────────────────────────────

@pytest.mark.django_db
class TestLegalSearchEndpoint:
    def test_search_requires_query(self, prosecution_client, loaded_sections):
        response = prosecution_client.post(
            "/api/legal-sources/search/", {}, format="json"
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_search_theft_returns_section_303(self, prosecution_client, loaded_sections):
        response = prosecution_client.post(
            "/api/legal-sources/search/",
            {"query": "theft dishonestly movable property", "top_k": 5},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["total"] > 0
        references = [r["reference"] for r in data["results"]]
        assert any("303" in ref for ref in references), (
            f"Expected section 303 in results, got: {references}"
        )

    def test_search_hurt_returns_relevant_section(self, prosecution_client, loaded_sections):
        response = prosecution_client.post(
            "/api/legal-sources/search/",
            {"query": "grievous hurt punishment imprisonment"},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["total"] > 0
        headings = [r["heading"].lower() for r in data["results"]]
        assert any("hurt" in h for h in headings)

    def test_search_results_have_required_fields(self, prosecution_client, loaded_sections):
        response = prosecution_client.post(
            "/api/legal-sources/search/",
            {"query": "murder death culpable homicide"},
            format="json",
        )
        data = response.json()
        required = {
            "result_type", "object_id", "act_code", "reference",
            "heading", "snippet", "source_url", "verification_status",
            "is_authoritative", "combined_score",
        }
        for result in data["results"]:
            missing = required - set(result.keys())
            assert not missing, f"Missing fields in result: {missing}"

    def test_search_filter_by_act(self, prosecution_client, loaded_sections):
        response = prosecution_client.post(
            "/api/legal-sources/search/",
            {"query": "punishment imprisonment", "acts": ["BNS"], "top_k": 10},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        for result in response.json()["results"]:
            assert result["act_code"] == "BNS"

    def test_search_unauthenticated(self, anon_client):
        response = anon_client.post(
            "/api/legal-sources/search/",
            {"query": "theft"},
            format="json",
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_search_top_k_respected(self, prosecution_client, loaded_sections):
        response = prosecution_client.post(
            "/api/legal-sources/search/",
            {"query": "punishment", "top_k": 2},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        assert len(response.json()["results"]) <= 2

    def test_search_result_scores_ordered(self, prosecution_client, loaded_sections):
        """Results must be sorted by combined_score descending."""
        response = prosecution_client.post(
            "/api/legal-sources/search/",
            {"query": "theft movable property dishonestly", "top_k": 10},
            format="json",
        )
        scores = [r["combined_score"] for r in response.json()["results"]]
        assert scores == sorted(scores, reverse=True), (
            "Results are not sorted by combined_score descending."
        )
