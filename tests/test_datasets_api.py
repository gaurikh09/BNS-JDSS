"""
tests/test_datasets_api.py
────────────────────────────
Integration tests for the datasets annotation API and retrieval evaluation.

Covers:
- LegalNER CRUD + filtering
- EvidenceClaim CRUD + filtering
- ContradictionExample CRUD + filtering
- RetrievalBenchmark CRUD
- Dataset stats endpoint
- Retrieval evaluation metrics

Run:
    pytest tests/test_datasets_api.py -v
"""

import uuid
import pytest
from rest_framework import status


# ── Fixtures ──────────────────────────────────────────────────────────

@pytest.fixture
def ner_annotation(db):
    from apps.datasets.models import LegalNERAnnotation, NERLabel
    return LegalNERAnnotation.objects.create(
        document_id=uuid.uuid4(),
        source_type="FIR",
        start_char=10,
        end_char=20,
        text_span="Rajesh Sharma",
        label=NERLabel.PERSON,
        annotation="Test annotation",
    )


@pytest.fixture
def ev_claim(db):
    from apps.datasets.models import EvidenceClaimRelationship, EvidenceClaimLabel
    return EvidenceClaimRelationship.objects.create(
        case_id=uuid.uuid4(),
        claim_id=uuid.uuid4(),
        evidence_id=uuid.uuid4(),
        relationship_label=EvidenceClaimLabel.SUPPORTS,
        annotation_rationale="Evidence supports the claim.",
    )


@pytest.fixture
def contradiction_example(db):
    from apps.datasets.models import ContradictionExample, ContradictionLabel
    return ContradictionExample.objects.create(
        text_a="The incident occurred at 9:30 PM.",
        text_b="The incident occurred at 9:00 PM.",
        source_a="FIR",
        source_b="Complaint",
        relationship_label=ContradictionLabel.POSSIBLE_INCONSISTENCY,
        explanation="Times differ by 30 minutes.",
        is_ai_generated=True,
    )


@pytest.fixture
def benchmark_item(db):
    from apps.datasets.models import RetrievalBenchmarkItem
    return RetrievalBenchmarkItem.objects.create(
        query_id="RBQ-001",
        user_query="What is the punishment for theft under BNS?",
        relevant_source_ids=[],
        query_type="SPECIFIC_SECTION",
        reviewer_status="REVIEWED",
    )


# ── LegalNER tests ─────────────────────────────────────────────────────

@pytest.mark.django_db
class TestLegalNER:
    def test_list_ner(self, prosecution_client, ner_annotation):
        response = prosecution_client.get("/api/datasets/ner/")
        assert response.status_code == status.HTTP_200_OK

    def test_create_ner(self, prosecution_client):
        response = prosecution_client.post("/api/datasets/ner/", {
            "document_id": str(uuid.uuid4()),
            "source_type": "FIR",
            "start_char": 0,
            "end_char": 15,
            "text_span": "Test Person",
            "label": "PERSON",
        }, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["label"] == "PERSON"

    def test_filter_by_label(self, prosecution_client, ner_annotation):
        response = prosecution_client.get("/api/datasets/ner/?label=PERSON")
        assert response.status_code == status.HTTP_200_OK
        results = response.json()
        if isinstance(results, dict):
            results = results.get("results", [])
        for a in results:
            assert a["label"] == "PERSON"

    def test_filter_by_split(self, prosecution_client, ner_annotation):
        from apps.datasets.models import LegalNERAnnotation, SplitType
        ner_annotation.split = SplitType.TRAIN
        ner_annotation.save()
        response = prosecution_client.get("/api/datasets/ner/?split=TRAIN")
        assert response.status_code == status.HTTP_200_OK

    def test_ner_detail(self, prosecution_client, ner_annotation):
        response = prosecution_client.get(f"/api/datasets/ner/{ner_annotation.id}/")
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["text_span"] == "Rajesh Sharma"

    def test_unauthenticated_blocked(self, anon_client):
        response = anon_client.get("/api/datasets/ner/")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED


# ── Evidence-Claim tests ────────────────────────────────────────────────

@pytest.mark.django_db
class TestEvidenceClaim:
    def test_list_evclaims(self, prosecution_client, ev_claim):
        response = prosecution_client.get("/api/datasets/evidence-claims/")
        assert response.status_code == status.HTTP_200_OK

    def test_create_evclaim(self, prosecution_client):
        response = prosecution_client.post("/api/datasets/evidence-claims/", {
            "case_id": str(uuid.uuid4()),
            "claim_id": str(uuid.uuid4()),
            "evidence_id": str(uuid.uuid4()),
            "relationship_label": "CONTRADICTS",
            "annotation_rationale": "Evidence contradicts the claim.",
        }, format="json")
        assert response.status_code == status.HTTP_201_CREATED

    def test_filter_by_label(self, prosecution_client, ev_claim):
        response = prosecution_client.get("/api/datasets/evidence-claims/?label=SUPPORTS")
        assert response.status_code == status.HTTP_200_OK

    def test_evclaim_detail(self, prosecution_client, ev_claim):
        response = prosecution_client.get(f"/api/datasets/evidence-claims/{ev_claim.id}/")
        assert response.status_code == status.HTTP_200_OK


# ── Contradiction tests ────────────────────────────────────────────────

@pytest.mark.django_db
class TestContradiction:
    def test_list_contradictions(self, prosecution_client, contradiction_example):
        response = prosecution_client.get("/api/datasets/contradictions/")
        assert response.status_code == status.HTTP_200_OK

    def test_create_contradiction(self, prosecution_client):
        response = prosecution_client.post("/api/datasets/contradictions/", {
            "text_a": "Statement A",
            "text_b": "Statement B",
            "relationship_label": "DIRECT_CONTRADICTION",
            "explanation": "Directly contradictory.",
            "is_ai_generated": False,
        }, format="json")
        assert response.status_code == status.HTTP_201_CREATED

    def test_filter_by_label(self, prosecution_client, contradiction_example):
        response = prosecution_client.get("/api/datasets/contradictions/?label=POSSIBLE_INCONSISTENCY")
        assert response.status_code == status.HTTP_200_OK

    def test_contradiction_detail(self, prosecution_client, contradiction_example):
        response = prosecution_client.get(f"/api/datasets/contradictions/{contradiction_example.id}/")
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["is_ai_generated"] is True


# ── Retrieval Benchmark tests ──────────────────────────────────────────

@pytest.mark.django_db
class TestRetrievalBenchmark:
    def test_list_benchmark(self, prosecution_client, benchmark_item):
        response = prosecution_client.get("/api/datasets/retrieval-benchmark/")
        assert response.status_code == status.HTTP_200_OK

    def test_create_benchmark_item(self, prosecution_client):
        response = prosecution_client.post("/api/datasets/retrieval-benchmark/", {
            "query_id": "RBQ-002",
            "user_query": "What is bail under BNSS?",
            "relevant_source_ids": [],
            "query_type": "PROCEDURAL",
        }, format="json")
        assert response.status_code == status.HTTP_201_CREATED

    def test_benchmark_detail(self, prosecution_client, benchmark_item):
        response = prosecution_client.get(f"/api/datasets/retrieval-benchmark/{benchmark_item.id}/")
        assert response.status_code == status.HTTP_200_OK
        assert response.json()["query_id"] == "RBQ-001"


# ── Dataset Stats ──────────────────────────────────────────────────────

@pytest.mark.django_db
class TestDatasetStats:
    def test_stats_returns_counts(self, prosecution_client, ner_annotation, ev_claim,
                                    contradiction_example, benchmark_item):
        response = prosecution_client.get("/api/datasets/stats/")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "legal_ner" in data
        assert "evidence_claims" in data
        assert "contradictions" in data
        assert "retrieval_benchmark" in data
        assert data["legal_ner"]["total"] >= 1
        assert data["contradictions"]["total"] >= 1


# ── Retrieval Evaluation ──────────────────────────────────────────────

@pytest.mark.django_db
class TestRetrievalEvaluation:
    def test_eval_with_no_benchmark(self, db):
        from ai.evaluation.retrieval_eval import evaluate_retrieval
        report = evaluate_retrieval()
        assert report.total_queries == 0
        assert report.evaluated_queries == 0

    def test_eval_with_benchmark(self, db, prosecution_user):
        from apps.datasets.models import RetrievalBenchmarkItem, ReviewerStatus
        from apps.legal_sources.models import Act, Section, VerificationStatus
        from ai.evaluation.retrieval_eval import evaluate_retrieval
        from ai.llm.base_adapter import reset_adapter_cache

        # Create KB
        act = Act.objects.create(code="BNS", full_name="Bharatiya Nyaya Sanhita", year=2023)
        sec = Section.objects.create(
            act=act, section_number="303", heading="Theft",
            statutory_text="Whoever intending to take dishonestly any movable property commits theft.",
            verification_status=VerificationStatus.EXTRACTED,
        )

        # Create benchmark item
        RetrievalBenchmarkItem.objects.create(
            query_id="RBQ-TEST-001",
            user_query="theft dishonestly movable property",
            relevant_source_ids=[sec.id],
            query_type="CONDUCT_DESCRIPTION",
            reviewer_status=ReviewerStatus.REVIEWED,
        )

        reset_adapter_cache()
        report = evaluate_retrieval(top_k=10, use_reviewed_only=True)
        assert report.total_queries == 1
        assert report.evaluated_queries == 1
        # With BM25, theft query should find section 303
        assert report.mean_recall_at_5 > 0 or report.coverage > 0
        reset_adapter_cache()

    def test_eval_report_summary(self, db, prosecution_user):
        from ai.evaluation.retrieval_eval import evaluate_retrieval
        report = evaluate_retrieval()
        summary = report.summary()
        assert "Retrieval Evaluation Report" in summary

    def test_eval_metrics_calculation(self, db):
        from ai.evaluation.retrieval_eval import (
            _recall_at_k, _precision_at_k, _reciprocal_rank
        )
        relevant = {1, 2, 3}
        retrieved = [5, 1, 4, 2, 3]
        assert _recall_at_k(relevant, retrieved, 5) == 1.0  # all 3 found in top-5
        assert _recall_at_k(relevant, retrieved, 1) == 0.0  # rank 1 is 5 (not relevant)
        assert _precision_at_k(relevant, retrieved, 5) == 0.6  # 3 out of 5
        assert _reciprocal_rank(relevant, retrieved) == 0.5  # first relevant at rank 2
