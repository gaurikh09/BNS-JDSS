"""
tests/test_rag_pipeline.py
───────────────────────────
Unit and integration tests for the RAG pipeline components:
- build_case_snapshot()
- build_retrieval_query()
- run_retrieval()
- save_findings()
- case analysis prompt template
- mock adapter case analysis routing
- end-to-end pipeline integrity

Run:
    pytest tests/test_rag_pipeline.py -v
"""

import os
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")


# ── Snapshot builder tests ────────────────────────────────────────────

@pytest.mark.django_db
class TestCaseSnapshot:
    @pytest.fixture
    def rich_case(self, db, prosecution_user, defence_user):
        from apps.cases.models import Case, CaseStage, CaseCategory
        from apps.legal_sources.models import Act, Section, VerificationStatus
        from apps.submissions.models import Submission, SubmissionParty, SubmissionType
        from apps.evidence.models import EvidenceItem, EvidenceCategory
        from apps.witnesses.models import Witness, WitnessRole

        case = Case.objects.create(
            case_number="SNAP/TEST/001",
            title="Snapshot Test Case",
            stage=CaseStage.CHARGE_FRAMING,
            category=CaseCategory.NON_BAILABLE,
            is_synthetic=True,
            created_by=prosecution_user,
            incident_summary="Test incident for snapshot testing.",
            applicable_acts=["BNS", "BNSS"],
        )
        act = Act.objects.create(code="BNS", full_name="Bharatiya Nyaya Sanhita", year=2023)
        Section.objects.create(
            act=act, section_number="303", heading="Theft",
            statutory_text="Movable property taken dishonestly.",
            verification_status=VerificationStatus.EXTRACTED,
        )
        Submission.objects.create(
            case=case, party=SubmissionParty.PROSECUTION,
            submission_type=SubmissionType.WRITTEN_SUBMISSION,
            summary="Prosecution: theft under s.303 BNS.",
            filed_by=prosecution_user,
        )
        Submission.objects.create(
            case=case, party=SubmissionParty.DEFENCE,
            submission_type=SubmissionType.WRITTEN_SUBMISSION,
            summary="Defence: identification disputed.",
            filed_by=defence_user,
        )
        EvidenceItem.objects.create(
            case=case, evidence_ref="Ex. T-1",
            category=EvidenceCategory.PHYSICAL,
            description="Test physical evidence.",
            registered_by=prosecution_user,
        )
        Witness.objects.create(
            case=case, name="Test Witness (Synthetic)",
            role=WitnessRole.EYEWITNESS,
            is_protected=False,
            registered_by=prosecution_user,
        )
        return case

    def test_snapshot_has_required_keys(self, rich_case):
        from apps.analysis.services import build_case_snapshot
        snap = build_case_snapshot(rich_case)
        required = {
            "case_number", "title", "stage", "stage_display",
            "incident_summary", "applicable_acts",
            "parties", "prosecution_claims", "defence_claims",
            "disputed_issues", "evidence_items", "witnesses",
            "procedural_events", "cited_sections", "is_synthetic",
        }
        missing = required - set(snap.keys())
        assert not missing, f"Missing snapshot keys: {missing}"

    def test_snapshot_contains_case_number(self, rich_case):
        from apps.analysis.services import build_case_snapshot
        snap = build_case_snapshot(rich_case)
        assert snap["case_number"] == "SNAP/TEST/001"

    def test_snapshot_separates_prosecution_and_defence(self, rich_case, prosecution_user,
                                                          defence_user):
        from apps.analysis.services import build_case_snapshot
        from apps.submissions.services import analyse_submission
        from apps.submissions.models import Submission
        from ai.llm.base_adapter import reset_adapter_cache

        reset_adapter_cache()
        for sub in Submission.objects.filter(case=rich_case):
            analyse_submission(sub, force=True)
        reset_adapter_cache()

        snap = build_case_snapshot(rich_case)
        # After analysis, both parties should have claims
        assert isinstance(snap["prosecution_claims"], list)
        assert isinstance(snap["defence_claims"], list)

    def test_snapshot_includes_evidence(self, rich_case):
        from apps.analysis.services import build_case_snapshot
        snap = build_case_snapshot(rich_case)
        assert len(snap["evidence_items"]) >= 1
        assert snap["evidence_items"][0]["ref"] == "Ex. T-1"

    def test_snapshot_includes_witnesses(self, rich_case):
        from apps.analysis.services import build_case_snapshot
        snap = build_case_snapshot(rich_case)
        assert len(snap["witnesses"]) >= 1

    def test_snapshot_is_synthetic_flag(self, rich_case):
        from apps.analysis.services import build_case_snapshot
        snap = build_case_snapshot(rich_case)
        assert snap["is_synthetic"] is True


# ── Retrieval query builder ───────────────────────────────────────────

class TestRetrievalQueryBuilder:
    def test_query_non_empty(self):
        from apps.analysis.services import build_retrieval_query
        snap = {
            "incident_summary": "Accused committed theft on 14 March 2024.",
            "cited_sections": ["BNS s.303"],
            "disputed_issues": [{"description": "Whether theft is proved."}],
            "prosecution_claims": [{"text": "Property was recovered."}],
            "defence_claims": [{"text": "Identification is disputed."}],
        }
        query = build_retrieval_query(snap)
        assert len(query) > 0

    def test_query_includes_incident_summary(self):
        from apps.analysis.services import build_retrieval_query
        snap = {
            "incident_summary": "Unique test phrase for query builder.",
            "cited_sections": [],
            "disputed_issues": [],
            "prosecution_claims": [],
            "defence_claims": [],
        }
        query = build_retrieval_query(snap)
        assert "Unique test phrase" in query

    def test_query_includes_cited_sections(self):
        from apps.analysis.services import build_retrieval_query
        snap = {
            "incident_summary": "Test.",
            "cited_sections": ["BNS s.303", "BNS s.115"],
            "disputed_issues": [],
            "prosecution_claims": [],
            "defence_claims": [],
        }
        query = build_retrieval_query(snap)
        assert "303" in query or "115" in query

    def test_query_within_length_limit(self):
        from apps.analysis.services import build_retrieval_query
        snap = {
            "incident_summary": "x" * 1000,
            "cited_sections": [f"BNS s.{i}" for i in range(50)],
            "disputed_issues": [{"description": "y" * 300} for _ in range(10)],
            "prosecution_claims": [{"text": "z" * 200} for _ in range(10)],
            "defence_claims": [{"text": "w" * 200} for _ in range(10)],
        }
        query = build_retrieval_query(snap)
        assert len(query) <= 900

    def test_empty_snapshot_returns_fallback(self):
        from apps.analysis.services import build_retrieval_query
        query = build_retrieval_query({})
        assert len(query) > 0  # falls back to default query string


# ── Retrieval function ────────────────────────────────────────────────

@pytest.mark.django_db
class TestRunRetrieval:
    @pytest.fixture
    def kb_sections(self, db):
        from apps.legal_sources.models import Act, Section, VerificationStatus
        act = Act.objects.create(code="BNS", full_name="Bharatiya Nyaya Sanhita", year=2023)
        secs = []
        data = [
            ("303", "Theft", "Movable property taken dishonestly without consent."),
            ("115", "Grievous hurt", "Voluntarily causes grievous hurt shall be punished."),
            ("100", "Murder", "Culpable homicide is murder if done with intention of causing death."),
        ]
        for num, heading, text in data:
            secs.append(Section.objects.create(
                act=act, section_number=num, heading=heading,
                statutory_text=text,
                verification_status=VerificationStatus.EXTRACTED,
            ))
        return secs

    def test_retrieval_returns_results(self, kb_sections, prosecution_user):
        from apps.cases.models import Case
        from apps.analysis.services import run_retrieval
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()

        case = Case.objects.create(
            case_number="RET/TEST/001", title="Retrieval Test",
            is_synthetic=True, created_by=prosecution_user,
        )
        results = run_retrieval("theft movable property dishonestly", case, top_k=5)
        assert isinstance(results, list)
        assert len(results) >= 1
        reset_adapter_cache()

    def test_retrieval_result_has_required_fields(self, kb_sections, prosecution_user):
        from apps.cases.models import Case
        from apps.analysis.services import run_retrieval
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()

        case = Case.objects.create(
            case_number="RET/TEST/002", title="Retrieval Fields Test",
            is_synthetic=True, created_by=prosecution_user,
        )
        results = run_retrieval("theft", case, top_k=3)
        if results:
            required = {"reference", "heading", "snippet", "verification_status",
                        "is_authoritative", "combined_score"}
            for r in results:
                missing = required - set(r.keys())
                assert not missing, f"Missing fields in result: {missing}"
        reset_adapter_cache()

    def test_retrieval_theft_query_top_result(self, kb_sections, prosecution_user):
        from apps.cases.models import Case
        from apps.analysis.services import run_retrieval
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()

        case = Case.objects.create(
            case_number="RET/TEST/003", title="Retrieval Top Result Test",
            is_synthetic=True, created_by=prosecution_user,
        )
        results = run_retrieval("theft dishonestly movable property", case, top_k=5)
        references = [r.get("reference", "") for r in results]
        assert any("303" in ref for ref in references), (
            f"Section 303 should appear in top results for theft query. Got: {references}"
        )
        reset_adapter_cache()

    def test_retrieval_empty_kb_returns_empty(self, db, prosecution_user):
        from apps.cases.models import Case
        from apps.analysis.services import run_retrieval
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()

        case = Case.objects.create(
            case_number="RET/EMPTY/001", title="Empty KB Test",
            is_synthetic=True, created_by=prosecution_user,
        )
        # No sections in DB
        results = run_retrieval("theft", case, top_k=5)
        assert results == []
        reset_adapter_cache()


# ── Save findings ──────────────────────────────────────────────────────

@pytest.mark.django_db
class TestSaveFindings:
    @pytest.fixture
    def bare_analysis(self, db, prosecution_user):
        from apps.cases.models import Case, CaseStage
        from apps.analysis.models import CaseAnalysis, AnalysisStatus
        case = Case.objects.create(
            case_number="SAVE/FIND/001", title="Save Findings Test",
            is_synthetic=True, created_by=prosecution_user,
        )
        return CaseAnalysis.objects.create(
            case=case, version=1,
            trigger="MANUAL", status=AnalysisStatus.RUNNING,
        )

    def test_findings_saved_from_mock_output(self, bare_analysis):
        from apps.analysis.services import save_findings
        from ai.llm.mock_adapter import MockAdapter

        adapter = MockAdapter()
        raw = adapter._case_analysis_output("")
        n = save_findings(bare_analysis, raw, [], {})
        assert n >= 1
        assert bare_analysis.findings.count() >= 1

    def test_all_finding_types_present(self, bare_analysis):
        from apps.analysis.services import save_findings
        from apps.analysis.models import FindingType
        from ai.llm.mock_adapter import MockAdapter

        raw = MockAdapter()._case_analysis_output("")
        save_findings(bare_analysis, raw, [], {})

        present_types = set(
            bare_analysis.findings.values_list("finding_type", flat=True)
        )
        expected_types = {
            FindingType.AGREED_FACT, FindingType.DISPUTED_FACT,
            FindingType.LEGAL_INGREDIENT, FindingType.UNCERTAINTY,
        }
        missing = expected_types - present_types
        assert not missing, f"Expected finding types missing: {missing}"

    def test_findings_have_sequence_numbers(self, bare_analysis):
        from apps.analysis.services import save_findings
        from ai.llm.mock_adapter import MockAdapter

        raw = MockAdapter()._case_analysis_output("")
        save_findings(bare_analysis, raw, [], {})

        seqs = list(bare_analysis.findings.values_list("sequence", flat=True).order_by("sequence"))
        assert seqs == sorted(seqs), "Sequence numbers must be in order."
        assert len(set(seqs)) == len(seqs), "Sequence numbers must be unique."

    def test_uncertainty_finding_always_created(self, bare_analysis):
        from apps.analysis.services import save_findings
        from apps.analysis.models import FindingType
        from ai.llm.mock_adapter import MockAdapter

        raw = MockAdapter()._case_analysis_output("")
        save_findings(bare_analysis, raw, [], {})

        uncertainty_findings = bare_analysis.findings.filter(
            finding_type=FindingType.UNCERTAINTY
        )
        assert uncertainty_findings.exists(), (
            "At least one UNCERTAINTY finding must always be created."
        )

    def test_all_findings_start_as_pending_review(self, bare_analysis):
        from apps.analysis.services import save_findings
        from ai.llm.mock_adapter import MockAdapter

        raw = MockAdapter()._case_analysis_output("")
        save_findings(bare_analysis, raw, [], {})

        for finding in bare_analysis.findings.all():
            assert finding.review_status == "PENDING", (
                f"Finding {finding.id} has review_status={finding.review_status}, "
                "expected PENDING."
            )

    def test_empty_raw_creates_uncertainty_only(self, bare_analysis):
        from apps.analysis.services import save_findings

        raw = {"uncertainty": "Mock uncertainty for empty output test."}
        n = save_findings(bare_analysis, raw, [], {})
        assert n >= 1
        assert bare_analysis.findings.filter(heading="AI Uncertainty Statement").exists()


# ── Full pipeline end-to-end ──────────────────────────────────────────

@pytest.mark.django_db
class TestFullPipelineIntegrity:
    @pytest.fixture
    def pipeline_case(self, db, prosecution_user, defence_user):
        from apps.cases.models import Case, CaseStage, CaseCategory
        from apps.legal_sources.models import Act, Section, VerificationStatus
        from apps.submissions.models import Submission, SubmissionParty, SubmissionType

        case = Case.objects.create(
            case_number="PIPE/E2E/001",
            title="Full Pipeline E2E Test",
            stage=CaseStage.CHARGE_FRAMING,
            category=CaseCategory.NON_BAILABLE,
            is_synthetic=True,
            created_by=prosecution_user,
            incident_summary="Alleged theft BNS 303. Accused apprehended at scene.",
        )
        act = Act.objects.create(code="BNS", full_name="Bharatiya Nyaya Sanhita", year=2023)
        Section.objects.create(
            act=act, section_number="303", heading="Theft",
            statutory_text="Whoever intending to take dishonestly movable property commits theft.",
            punishment="Rigorous imprisonment 1-3 years and fine.",
            bailable=False, cognizable=True,
            verification_status=VerificationStatus.EXTRACTED,
        )
        Section.objects.create(
            act=act, section_number="115", heading="Grievous hurt",
            statutory_text="Whoever voluntarily causes grievous hurt shall be punished.",
            verification_status=VerificationStatus.EXTRACTED,
        )
        Submission.objects.create(
            case=case, party=SubmissionParty.PROSECUTION,
            submission_type=SubmissionType.WRITTEN_SUBMISSION,
            summary="Section 303 BNS. Property recovered. Witness identified accused.",
            filed_by=prosecution_user,
        )
        Submission.objects.create(
            case=case, party=SubmissionParty.DEFENCE,
            submission_type=SubmissionType.WRITTEN_SUBMISSION,
            summary="Identification disputed. Injuries are not grievous hurt.",
            filed_by=defence_user,
        )
        return case

    def test_pipeline_completes_successfully(self, pipeline_case, prosecution_user):
        from apps.analysis.services import run_case_analysis
        from apps.analysis.models import AnalysisStatus
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()

        analysis = run_case_analysis(pipeline_case, requested_by=prosecution_user)

        assert analysis.status == AnalysisStatus.COMPLETED
        assert analysis.error_message == ""
        reset_adapter_cache()

    def test_pipeline_creates_findings(self, pipeline_case, prosecution_user):
        from apps.analysis.services import run_case_analysis
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()

        analysis = run_case_analysis(pipeline_case, requested_by=prosecution_user)

        assert analysis.findings.count() >= 5
        reset_adapter_cache()

    def test_pipeline_records_provenance(self, pipeline_case, prosecution_user):
        from apps.analysis.services import run_case_analysis
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()

        analysis = run_case_analysis(pipeline_case, requested_by=prosecution_user)

        assert analysis.llm_model != ""
        assert analysis.template_version != ""
        assert analysis.started_at is not None
        assert analysis.completed_at is not None
        assert analysis.completed_at >= analysis.started_at
        reset_adapter_cache()

    def test_pipeline_snapshot_immutable_after_creation(self, pipeline_case, prosecution_user):
        """The case_snapshot stored in the analysis must not change after creation."""
        from apps.analysis.services import run_case_analysis
        from apps.analysis.models import CaseAnalysis
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()

        analysis = run_case_analysis(pipeline_case, requested_by=prosecution_user)
        original_snapshot = dict(analysis.case_snapshot)

        # Simulate a case update after analysis
        pipeline_case.stage = "TRIAL"
        pipeline_case.save()

        # Reload analysis from DB
        analysis.refresh_from_db()
        assert analysis.case_snapshot == original_snapshot, (
            "case_snapshot must not change after analysis creation."
        )
        reset_adapter_cache()

    def test_pipeline_executive_summary_labelled(self, pipeline_case, prosecution_user):
        from apps.analysis.services import run_case_analysis
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()

        analysis = run_case_analysis(pipeline_case, requested_by=prosecution_user)

        assert "AI-GENERATED" in analysis.executive_summary
        reset_adapter_cache()

    def test_pipeline_versions_increment(self, pipeline_case, prosecution_user):
        from apps.analysis.services import run_case_analysis
        from ai.llm.base_adapter import reset_adapter_cache

        reset_adapter_cache()
        a1 = run_case_analysis(pipeline_case, requested_by=prosecution_user)
        reset_adapter_cache()
        a2 = run_case_analysis(pipeline_case, requested_by=prosecution_user)
        reset_adapter_cache()

        assert a2.version == a1.version + 1

    def test_pipeline_both_parties_in_snapshot(self, pipeline_case, prosecution_user):
        from apps.analysis.services import run_case_analysis
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()

        analysis = run_case_analysis(pipeline_case, requested_by=prosecution_user)

        snap = analysis.case_snapshot
        assert "prosecution_claims" in snap
        assert "defence_claims" in snap
        reset_adapter_cache()

    def test_no_guilt_determination_in_findings(self, pipeline_case, prosecution_user):
        """
        No finding content should contain a direct guilt/innocence determination.
        The AI must never output 'the accused is guilty' or equivalent.
        """
        from apps.analysis.services import run_case_analysis
        from ai.llm.base_adapter import reset_adapter_cache
        reset_adapter_cache()

        analysis = run_case_analysis(pipeline_case, requested_by=prosecution_user)

        for finding in analysis.findings.all():
            text = finding.content.lower()
            for prohibited in ("is guilty", "is innocent", "is convicted",
                               "must be acquitted", "is proved guilty"):
                assert prohibited not in text, (
                    f"Finding contains prohibited conclusory language '{prohibited}': "
                    f"{finding.content[:200]}"
                )
        reset_adapter_cache()

    def test_case_analysis_prompt_routing(self):
        """Mock adapter must route case analysis prompts to _case_analysis_output."""
        from ai.llm.mock_adapter import MockAdapter
        adapter = MockAdapter()
        result = adapter.generate_structured([
            {"role": "system", "content": "You are a legal assistant."},
            {"role": "user",   "content": (
                "Produce a structured analysis with agreed_facts, disputed_facts, "
                "legal_ingredients, executive_summary, key_questions, uncertainty."
            )},
        ])
        assert "agreed_facts" in result
        assert "disputed_facts" in result
        assert "legal_ingredients" in result
        assert "executive_summary" in result
        assert "uncertainty" in result
        assert "AI-GENERATED" in result.get("executive_summary", "")
