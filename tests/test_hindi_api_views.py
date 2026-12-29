"""Serializers, search endpoint, list search, stats and the search page for Hindi text."""
import pytest

from apps.legal_sources.models import Act, Section
from apps.legal_sources.serializers import HINDI_NOTE, SectionDetailSerializer, SectionListSerializer

OLD_DETAIL_FIELDS = {
    "id", "act", "act_code", "act_name", "section_number", "heading", "statutory_text",
    "plain_explanation", "plain_explanation_label", "explanation_generated_by", "ingredients",
    "exceptions", "punishment", "bailable", "cognizable", "replaces_ipc_section", "full_reference",
    "is_authoritative", "source_url", "access_date", "verification_status",
    "verification_status_display", "verified_by", "verified_at", "indexed", "amendments",
    "created_at", "updated_at",
}
OLD_LIST_FIELDS = {
    "id", "act", "act_code", "act_name", "section_number", "heading", "punishment", "bailable",
    "cognizable", "replaces_ipc_section", "verification_status", "verification_status_display",
    "indexed", "created_at",
}


@pytest.fixture
def sections(db):
    a = Act.objects.create(code="BNS", full_name="Bharatiya Nyaya Sanhita, 2023", year=2023)
    with_hi = Section.objects.create(
        act=a, section_number="103", heading="Punishment for murder",
        statutory_text="Whoever commits murder shall be punished with death.",
        title_hi="हत्या के लिए दंड", text_hi="103. (1) जो कोई हत्या करेगा, वह मृत्यु से दंडित किया जाएगा ।",
        hindi_status="verified", hindi_source="bns_hi.pdf p.40-40", hindi_extraction_method="ocr")
    review = Section.objects.create(
        act=a, section_number="2", heading="Definitions", statutory_text="In this Sanhita 2 ...",
        hindi_status="needs_review", hindi_reason="length_ratio",
        hindi_source="bns_hi.pdf p.2-3", hindi_extraction_method="ocr")
    plain = Section.objects.create(act=a, section_number="303", heading="Theft",
                                   statutory_text="Whoever commits theft ... BNS 2")
    return with_hi, review, plain


def test_detail_serializer_with_hindi(sections):
    data = SectionDetailSerializer(sections[0]).data
    assert OLD_DETAIL_FIELDS <= set(data)
    assert data["title_hi"] == "हत्या के लिए दंड"
    assert data["text_hi"].startswith("103.")
    assert data["hindi_status"] == "verified"
    assert data["hindi_source"] == "bns_hi.pdf p.40-40"
    assert data["hindi_note"] == HINDI_NOTE
    assert data["statutory_text"] == "Whoever commits murder shall be punished with death."


def test_detail_serializer_needs_review_hides_source(sections):
    data = SectionDetailSerializer(sections[1]).data
    assert data["hindi_status"] == "needs_review"
    assert data["title_hi"] == data["text_hi"] == data["hindi_source"] == data["hindi_extraction_method"] == ""
    assert data["hindi_note"] == ""
    assert Section.objects.get(pk=sections[1].pk).hindi_source == "bns_hi.pdf p.2-3"   # kept for the report


def test_detail_serializer_without_hindi(sections):
    data = SectionDetailSerializer(sections[2]).data
    assert data["hindi_status"] == "missing" and data["text_hi"] == ""


def test_list_serializer_additive(sections):
    data = SectionListSerializer(sections[0]).data
    assert OLD_LIST_FIELDS <= set(data)
    assert set(data) - OLD_LIST_FIELDS == {"title_hi", "hindi_status"}
    assert "text_hi" not in data


def test_detail_endpoint(admin_client, sections):
    r = admin_client.get(f"/api/legal-sources/sections/{sections[0].pk}/")
    assert r.status_code == 200 and r.json()["title_hi"] == "हत्या के लिए दंड"


def test_list_search_english_unchanged(admin_client, sections):
    ids = {x["id"] for x in admin_client.get("/api/legal-sources/sections/?search=2").json()["results"]}
    assert ids == {sections[1].pk, sections[2].pk}      # Hindi text "103. (1)" is not searched
    ids = {x["id"] for x in admin_client.get("/api/legal-sources/sections/?search=murder").json()["results"]}
    assert ids == {sections[0].pk}


def test_list_search_devanagari(admin_client, sections):
    r = admin_client.get("/api/legal-sources/sections/?search=हत्या")
    assert [x["id"] for x in r.json()["results"]] == [sections[0].pk]


def test_search_endpoint_attaches_hindi(admin_client, sections, monkeypatch):
    from apps.retrieval import services
    fake = [{"result_type": "section", "object_id": s.pk, "act_code": "BNS", "reference": f"Section {s.section_number}",
             "heading": s.heading, "snippet": "x", "source_url": "", "verification_status": "EXTRACTED",
             "is_authoritative": False, "bm25_score": 1.0, "vector_score": 1.0, "combined_score": 1.0}
            for s in sections]
    monkeypatch.setattr(services, "search_persistent_index", lambda *a, **k: [dict(r) for r in fake])
    r = admin_client.post("/api/legal-sources/search/", {"query": "हत्या की सजा"}, format="json")
    assert r.status_code == 200
    res = {x["object_id"]: x for x in r.json()["results"]}
    assert res[sections[0].pk]["title_hi"] == "हत्या के लिए दंड"
    assert res[sections[0].pk]["snippet_hi"].startswith("103.")
    assert "title_hi" not in res[sections[1].pk] and "title_hi" not in res[sections[2].pk]
    assert {"reference", "heading", "snippet", "combined_score"} <= set(res[sections[2].pk])


def test_stats_include_hindi_counts(admin_client, sections):
    s = admin_client.get("/api/legal-sources/stats/").json()["sections"]
    assert s["hindi"] == {"verified": 1, "needs_review": 1, "missing": 1, "unmatched": 0}
    assert "by_act" in s and "indexed" in s


def test_search_page_has_hindi_rendering(client, db):
    html = client.get("/app/legal-search/").content.decode("utf-8")
    assert 'lang="hi"' in html and "hindi-text" in html and "hindi_note" in html
    assert "English text is authoritative" in html
    assert "Hindi text not available" in html
