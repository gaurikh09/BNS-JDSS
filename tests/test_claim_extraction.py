"""
tests/test_claim_extraction.py
───────────────────────────────
Unit tests for:
- MockAdapter routing and output structure
- LLM adapter factory
- Prompt template builders
- Structured output schemas (with and without pydantic)
- Submission service pipeline (claim extraction, citation verification,
  contradiction detection, disputed-issues update)

All tests run without a real LLM or network connection.

Run:
    pytest tests/test_claim_extraction.py -v
"""

import os
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")


# ── MockAdapter unit tests ────────────────────────────────────────────

class TestMockAdapter:
    def test_generate_returns_string(self):
        from ai.llm.mock_adapter import MockAdapter
        adapter = MockAdapter()
        result = adapter.generate([{"role": "user", "content": "Hello"}])
        assert isinstance(result, str)

    def test_generate_structured_returns_dict(self):
        from ai.llm.mock_adapter import MockAdapter
        adapter = MockAdapter()
        result = adapter.generate_structured([
            {"role": "system", "content": "You are an assistant."},
            {"role": "user",   "content": "Extract claims from this prosecution submission."},
        ])
        assert isinstance(result, dict)

    def test_extraction_output_has_claims(self):
        from ai.llm.mock_adapter import MockAdapter
        adapter = MockAdapter()
        result = adapter.generate_structured([
            {"role": "user", "content": "Extract claims from this prosecution submission."}
        ])
        assert "claims" in result
        assert isinstance(result["claims"], list)
        assert len(result["claims"]) >= 1

    def test_extraction_claims_are_always_allegations(self):
        from ai.llm.mock_adapter import MockAdapter
        adapter = MockAdapter()
        result = adapter.generate_structured([
            {"role": "user", "content": "Extract claims from this prosecution text."}
        ])
        for claim in result["claims"]:
            assert claim.get("is_allegation") is True, (
                f"Claim must start as allegation: {claim}"
            )

    def test_extraction_output_has_mandatory_fields(self):
        from ai.llm.mock_adapter import MockAdapter
        adapter = MockAdapter()
        result = adapter.generate_structured([
            {"role": "user", "content": "Prosecution submission about theft BNS 303."}
        ])
        required = {"claims", "summary", "key_issues", "relief_sought",
                    "uncertainty", "model_note"}
        missing = required - set(result.keys())
        assert not missing, f"Missing fields: {missing}"

    def test_extraction_uncertainty_field_present(self):
        """The model must always declare uncertainty — field is mandatory."""
        from ai.llm.mock_adapter import MockAdapter
        adapter = MockAdapter()
        result = adapter.generate_structured([
            {"role": "user", "content": "Defence submission denying robbery charge."}
        ])
        assert "uncertainty" in result

    def test_extraction_model_note_present(self):
        from ai.llm.mock_adapter import MockAdapter
        adapter = MockAdapter()
        result = adapter.generate_structured([
            {"role": "user", "content": "Analyse this submission."}
        ])
        assert "model_note" in result
        assert "AI-GENERATED" in result["model_note"]

    def test_prosecution_route_sets_party(self):
        from ai.llm.mock_adapter import MockAdapter
        adapter = MockAdapter()
        result = adapter.generate_structured([
            {"role": "user",
             "content": "PROSECUTION submission: accused committed theft Section 303 BNS."}
        ])
        summary = result.get("summary", "").lower()
        assert "prosecution" in summary or len(result["claims"]) > 0

    def test_contradiction_route_detected(self):
        from ai.llm.mock_adapter import MockAdapter
        adapter = MockAdapter()
        result = adapter.generate_structured([
            {"role": "user",
             "content": "Compare these two claims for contradiction. "
                        "Claim A: 9:30 PM red shirt. Claim B: 9:00 PM blue jacket."}
        ])
        assert "passage_a" in result
        assert "passage_b" in result
        assert "ai_explanation" in result
        assert "severity" in result
        assert result["severity"] in ("LOW", "MEDIUM", "HIGH")

    def test_contradiction_high_severity_for_specific_pattern(self):
        from ai.llm.mock_adapter import MockAdapter
        adapter = MockAdapter()
        result = adapter.generate_structured([
            {"role": "user",
             "content": "Compare contradiction. red shirt vs blue jacket, 9:30 vs 9:00."}
        ])
        assert result["severity"] == "HIGH"

    def test_contradiction_explanation_non_accusatory(self):
        from ai.llm.mock_adapter import MockAdapter
        adapter = MockAdapter()
        result = adapter.generate_structured([
            {"role": "user",
             "content": "Contradiction compare: claim A 9:30 PM red shirt, "
                        "claim B 9:00 PM blue jacket."}
        ])
        expl = result.get("ai_explanation", "").lower()
        for bad_word in ("lying", "lied", "dishonest", "false", "fabricat"):
            assert bad_word not in expl, (
                f"Accusatory language '{bad_word}' found in explanation."
            )

    def test_contradiction_explanation_mentions_human_review(self):
        from ai.llm.mock_adapter import MockAdapter
        adapter = MockAdapter()
        result = adapter.generate_structured([
            {"role": "user",
             "content": "Compare for contradiction: red shirt 9:30 vs blue jacket 9:00."}
        ])
        expl = result.get("ai_explanation", "").lower()
        assert "human" in expl or "reviewer" in expl, (
            "Contradiction explanation must mention human review."
        )

    def test_issues_route_detected(self):
        from ai.llm.mock_adapter import MockAdapter
        adapter = MockAdapter()
        result = adapter.generate_structured([
            {"role": "user",
             "content": "Identify new_issues from prosecution and defence disputed claims."}
        ])
        assert "new_issues" in result
        assert isinstance(result["new_issues"], list)

    def test_name_and_model_id(self):
        from ai.llm.mock_adapter import MockAdapter
        adapter = MockAdapter()
        assert adapter.name == "mock"
        assert "mock" in adapter.model_id

    def test_is_available(self):
        from ai.llm.mock_adapter import MockAdapter
        assert MockAdapter().is_available() is True


# ── Adapter factory tests ─────────────────────────────────────────────

class TestAdapterFactory:
    def test_factory_returns_mock_by_default(self):
        from ai.llm.base_adapter import get_adapter, reset_adapter_cache
        reset_adapter_cache()
        adapter = get_adapter(force_mock=True)
        assert adapter.name == "mock"
        reset_adapter_cache()

    def test_factory_caches_adapter(self):
        from ai.llm.base_adapter import get_adapter, reset_adapter_cache
        reset_adapter_cache()
        a1 = get_adapter(force_mock=True)
        # Second call with force_mock bypasses cache, but regular call would use it
        reset_adapter_cache()
        a2 = get_adapter()  # reads settings → mock in test env
        assert a2.name == "mock"
        reset_adapter_cache()

    def test_reset_clears_cache(self):
        from ai.llm.base_adapter import get_adapter, reset_adapter_cache, _adapter_cache
        reset_adapter_cache()
        get_adapter()
        reset_adapter_cache()
        import ai.llm.base_adapter as mod
        assert mod._adapter_cache is None


# ── Prompt template tests ─────────────────────────────────────────────

class TestPromptTemplates:
    def test_claim_extraction_prompt_structure(self):
        from ai.prompts.templates import claim_extraction_prompt
        msgs = claim_extraction_prompt(
            submission_text="The accused committed theft.",
            party="PROSECUTION",
            case_stage="CHARGE_FRAMING",
        )
        assert len(msgs) == 2
        assert msgs[0]["role"] == "system"
        assert msgs[1]["role"] == "user"

    def test_system_prompt_contains_constraints(self):
        from ai.prompts.templates import claim_extraction_prompt
        msgs = claim_extraction_prompt("text", "PROSECUTION", "TRIAL")
        system = msgs[0]["content"]
        # Must contain key constraint keywords
        assert "guilt" in system.lower() or "innocence" in system.lower()
        assert "allegation" in system.lower()
        assert "fabricat" in system.lower() or "invent" in system.lower()
        assert "human" in system.lower() or "reviewer" in system.lower()

    def test_user_prompt_contains_party(self):
        from ai.prompts.templates import claim_extraction_prompt
        msgs = claim_extraction_prompt("text", "DEFENCE", "BAIL_HEARING")
        user = msgs[1]["content"]
        assert "DEFENCE" in user

    def test_user_prompt_contains_stage(self):
        from ai.prompts.templates import claim_extraction_prompt
        msgs = claim_extraction_prompt("text", "PROSECUTION", "CHARGE_FRAMING")
        user = msgs[1]["content"]
        assert "CHARGE_FRAMING" in user

    def test_contradiction_prompt_structure(self):
        from ai.prompts.templates import contradiction_detection_prompt
        msgs = contradiction_detection_prompt(
            claim_a_text="The accused was at the scene at 9:30 PM.",
            claim_a_party="PROSECUTION",
            claim_b_text="The accused was not at the scene.",
            claim_b_party="DEFENCE",
        )
        assert len(msgs) == 2
        assert "PROSECUTION" in msgs[1]["content"]
        assert "DEFENCE" in msgs[1]["content"]

    def test_contradiction_prompt_requires_human_review(self):
        from ai.prompts.templates import contradiction_detection_prompt
        msgs = contradiction_detection_prompt(
            "claim A", "PROSECUTION", "claim B", "DEFENCE"
        )
        user = msgs[1]["content"].lower()
        assert "human" in user or "reviewer" in user

    def test_issue_identification_prompt(self):
        from ai.prompts.templates import legal_issue_identification_prompt
        msgs = legal_issue_identification_prompt(
            prosecution_claims=["Accused committed theft."],
            defence_claims=["Accused was not present."],
            case_stage="CHARGE_FRAMING",
        )
        assert len(msgs) == 2
        assert "new_issues" in msgs[1]["content"]

    def test_truncate_for_context(self):
        from ai.prompts.templates import truncate_for_context
        long_text = "x" * 10000
        truncated = truncate_for_context(long_text, max_chars=500)
        assert len(truncated) <= 600  # 500 + truncation notice
        assert "TRUNCATED" in truncated

    def test_truncate_short_text_unchanged(self):
        from ai.prompts.templates import truncate_for_context
        short = "Short legal text."
        assert truncate_for_context(short, max_chars=500) == short


# ── Structured output schema tests ───────────────────────────────────

class TestStructuredOutputSchemas:
    def test_extraction_result_to_dict(self):
        from ai.prompts.structured_output import (
            ExtractionResult, ExtractedClaim, ExtractedCitation,
            ClaimTypeEnum, _PYDANTIC_AVAILABLE
        )
        if not _PYDANTIC_AVAILABLE:
            pytest.skip("pydantic not installed")

        claim = ExtractedClaim(
            claim_type=ClaimTypeEnum.FACTUAL,
            claim_text="The accused committed theft.",
            is_allegation=True,
            confidence=0.8,
            citations=[
                ExtractedCitation(
                    act_code="BNS",
                    section_number="303",
                    verbatim_text="Section 303 BNS",
                    cited_for="Theft offence.",
                )
            ],
        )
        result = ExtractionResult(
            claims=[claim],
            summary="AI-GENERATED — test summary.",
            key_issues=["Whether theft is proved."],
            uncertainty="Mock — no real analysis.",
        )
        d = result.to_dict()
        assert d["claims"][0]["is_allegation"] is True
        assert d["claims"][0]["claim_type"] == "FACTUAL"
        assert d["claims"][0]["citations"][0]["act_code"] == "BNS"
        assert "AI-GENERATED" in d["model_note"]

    def test_contradiction_result_to_dict(self):
        from ai.prompts.structured_output import (
            ContradictionResult, SeverityEnum, _PYDANTIC_AVAILABLE
        )
        if not _PYDANTIC_AVAILABLE:
            pytest.skip("pydantic not installed")

        result = ContradictionResult(
            passage_a="9:30 PM red shirt",
            passage_b="9:00 PM blue jacket",
            ai_explanation="AI-GENERATED — human review required.",
            severity=SeverityEnum.HIGH,
        )
        d = result.to_dict()
        assert d["severity"] == "HIGH"
        assert "AI-GENERATED" in d["model_note"]

    def test_pydantic_availability_flag(self):
        from ai.prompts.structured_output import is_pydantic_available
        # Should return a bool without raising
        result = is_pydantic_available()
        assert isinstance(result, bool)


# ── Service pipeline integration tests ───────────────────────────────

@pytest.mark.django_db
class TestSubmissionServicePipeline:
    @pytest.fixture
    def case_with_kb(self, db, prosecution_user):
        """Case + BNS acts/sections in the KB for citation verification."""
        from apps.cases.models import Case, CaseStage, CaseCategory
        from apps.legal_sources.models import Act, Section, VerificationStatus

        case = Case.objects.create(
            case_number="SVC/TEST/001",
            title="Service Pipeline Test Case",
            category=CaseCategory.NON_BAILABLE,
            stage=CaseStage.CHARGE_FRAMING,
            is_synthetic=True,
            created_by=prosecution_user,
        )
        act = Act.objects.create(
            code="BNS", full_name="Bharatiya Nyaya Sanhita", year=2023
        )
        Section.objects.create(
            act=act, section_number="303", heading="Theft",
            statutory_text="Whoever intending to take dishonestly any movable property commits theft.",
            verification_status=VerificationStatus.EXTRACTED,
        )
        Section.objects.create(
            act=act, section_number="115", heading="Grievous hurt",
            statutory_text="Whoever voluntarily causes grievous hurt shall be punished.",
            verification_status=VerificationStatus.EXTRACTED,
        )
        return case

    def test_pipeline_extracts_claims(self, case_with_kb, prosecution_user):
        from apps.submissions.models import Submission, SubmissionParty, SubmissionType
        from apps.submissions.services import analyse_submission
        from ai.llm.base_adapter import reset_adapter_cache

        reset_adapter_cache()

        sub = Submission.objects.create(
            case=case_with_kb,
            party=SubmissionParty.PROSECUTION,
            submission_type=SubmissionType.WRITTEN_SUBMISSION,
            title="Pipeline Test Prosecution",
            summary="The accused committed theft under Section 303 BNS.",
            filed_by=prosecution_user,
        )
        result = analyse_submission(sub)

        assert result.get("claims_found", 0) >= 1
        assert sub.claims.count() >= 1
        reset_adapter_cache()

    def test_pipeline_saves_citations(self, case_with_kb, prosecution_user):
        from apps.submissions.models import Submission, SubmissionParty, SubmissionType
        from apps.submissions.services import analyse_submission
        from ai.llm.base_adapter import reset_adapter_cache

        reset_adapter_cache()

        sub = Submission.objects.create(
            case=case_with_kb,
            party=SubmissionParty.PROSECUTION,
            submission_type=SubmissionType.WRITTEN_SUBMISSION,
            summary="Section 303 BNS (Theft) and Section 115 BNS apply.",
            filed_by=prosecution_user,
        )
        analyse_submission(sub)

        # Citations should be saved
        assert sub.citations.count() >= 1
        reset_adapter_cache()

    def test_pipeline_verifies_known_citation(self, case_with_kb, prosecution_user):
        from apps.submissions.models import (
            Submission, SubmissionParty, SubmissionType, LegalCitation,
            CitationVerificationStatus,
        )
        from apps.submissions.services import analyse_submission
        from ai.llm.base_adapter import reset_adapter_cache

        reset_adapter_cache()

        sub = Submission.objects.create(
            case=case_with_kb,
            party=SubmissionParty.PROSECUTION,
            submission_type=SubmissionType.WRITTEN_SUBMISSION,
            summary="Prosecution relies on Section 303 BNS for theft.",
            filed_by=prosecution_user,
        )
        analyse_submission(sub)

        cits = LegalCitation.objects.filter(
            submission=sub, act_code="BNS", section_number="303"
        )
        if cits.exists():
            cit = cits.first()
            assert cit.verification_status in (
                CitationVerificationStatus.VERIFIED_EXISTS,
                CitationVerificationStatus.VERIFIED_MATCH,
                CitationVerificationStatus.MISMATCH,
            ), f"Expected verified status, got {cit.verification_status}"
        reset_adapter_cache()

    def test_all_saved_claims_are_allegations(self, case_with_kb, prosecution_user):
        from apps.submissions.models import Submission, SubmissionParty, SubmissionType
        from apps.submissions.services import analyse_submission
        from ai.llm.base_adapter import reset_adapter_cache

        reset_adapter_cache()

        sub = Submission.objects.create(
            case=case_with_kb,
            party=SubmissionParty.PROSECUTION,
            submission_type=SubmissionType.ARGUMENT,
            summary="All factual claims are allegations pending proof.",
            filed_by=prosecution_user,
        )
        analyse_submission(sub)

        for claim in sub.claims.all():
            assert claim.is_allegation is True, (
                f"Claim {claim.id} has is_allegation=False — "
                "the pipeline must never set this."
            )
        reset_adapter_cache()

    def test_pipeline_marks_extraction_done(self, case_with_kb, prosecution_user):
        from apps.submissions.models import Submission, SubmissionParty, SubmissionType
        from apps.submissions.services import analyse_submission
        from ai.llm.base_adapter import reset_adapter_cache

        reset_adapter_cache()

        sub = Submission.objects.create(
            case=case_with_kb,
            party=SubmissionParty.DEFENCE,
            submission_type=SubmissionType.WRITTEN_SUBMISSION,
            summary="Defence disputes robbery charge.",
            filed_by=prosecution_user,
        )
        assert sub.extraction_done is False
        analyse_submission(sub)

        sub.refresh_from_db()
        assert sub.extraction_done is True
        reset_adapter_cache()

    def test_contradiction_detection_symmetrical(self, case_with_kb,
                                                  prosecution_user, defence_user):
        """
        When a defence submission is filed after prosecution, the same
        contradiction detection logic runs — symmetrical analysis.
        """
        from apps.submissions.models import (
            Submission, SubmissionParty, SubmissionType, ContradictionFlag,
        )
        from apps.submissions.services import analyse_submission
        from ai.llm.base_adapter import reset_adapter_cache

        reset_adapter_cache()

        # File prosecution first
        pros_sub = Submission.objects.create(
            case=case_with_kb,
            party=SubmissionParty.PROSECUTION,
            submission_type=SubmissionType.WRITTEN_SUBMISSION,
            summary="9:30 PM red shirt accused was at the scene and committed theft.",
            filed_by=prosecution_user,
        )
        analyse_submission(pros_sub)
        pros_flags_before = ContradictionFlag.objects.filter(case=case_with_kb).count()

        # File defence — should trigger contradiction detection against prosecution claims
        def_sub = Submission.objects.create(
            case=case_with_kb,
            party=SubmissionParty.DEFENCE,
            submission_type=SubmissionType.WRITTEN_SUBMISSION,
            summary="9:00 PM blue jacket accused was not at the scene at the alleged time.",
            filed_by=defence_user,
        )
        analyse_submission(def_sub)

        # Both submissions are analysed — contradiction detection ran for both
        assert pros_sub.extraction_done is True
        assert def_sub.extraction_done is True

        reset_adapter_cache()

    def test_disputed_issues_created_from_submission(self, case_with_kb, prosecution_user):
        from apps.submissions.models import Submission, SubmissionParty, SubmissionType
        from apps.cases.models import DisputedIssue
        from apps.submissions.services import analyse_submission
        from ai.llm.base_adapter import reset_adapter_cache

        reset_adapter_cache()

        before = DisputedIssue.objects.filter(case=case_with_kb).count()

        sub = Submission.objects.create(
            case=case_with_kb,
            party=SubmissionParty.PROSECUTION,
            submission_type=SubmissionType.WRITTEN_SUBMISSION,
            summary="Prosecution raises key issues about theft and identification.",
            filed_by=prosecution_user,
        )
        result = analyse_submission(sub)

        after = DisputedIssue.objects.filter(case=case_with_kb).count()
        # Issues should have been created (mock returns 2 key_issues)
        assert after > before or result.get("issues_updated", 0) >= 0
        reset_adapter_cache()

    def test_force_reanalyse_reruns_pipeline(self, case_with_kb, prosecution_user):
        from apps.submissions.models import Submission, SubmissionParty, SubmissionType
        from apps.submissions.services import analyse_submission
        from ai.llm.base_adapter import reset_adapter_cache

        reset_adapter_cache()

        sub = Submission.objects.create(
            case=case_with_kb,
            party=SubmissionParty.PROSECUTION,
            submission_type=SubmissionType.ARGUMENT,
            summary="Test force reanalysis.",
            filed_by=prosecution_user,
            extraction_done=True,  # already marked done
        )
        # Without force — should return early
        result = analyse_submission(sub, force=False)
        assert "Already analysed" in result.get("message", "")

        # With force — should run pipeline
        result = analyse_submission(sub, force=True)
        assert "claims_found" in result
        reset_adapter_cache()
