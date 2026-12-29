"""
tests/test_contradiction_labels.py
───────────────────────────────────
Contradiction detection with explicit relationship labels, the dataset rows
it records, and reviewing those rows. The LLM is replaced by a fake.

Run:
    pytest tests/test_contradiction_labels.py -v
"""

import pytest


class FakeAdapter:
    model_id = "fake"
    name = "fake"

    def __init__(self, response):
        self.response = response

    def generate_structured(self, messages, **kw):
        return dict(self.response)


@pytest.fixture
def claims(db, synthetic_case, prosecution_user, defence_user):
    from apps.submissions.models import Claim, Submission, SubmissionParty, SubmissionType
    pros = Submission.objects.create(case=synthetic_case, party=SubmissionParty.PROSECUTION,
                                     submission_type=SubmissionType.COMPLAINT, summary="p",
                                     filed_by=prosecution_user)
    defe = Submission.objects.create(case=synthetic_case, party=SubmissionParty.DEFENCE,
                                     submission_type=SubmissionType.WRITTEN_SUBMISSION, summary="d",
                                     filed_by=defence_user)
    a = Claim.objects.create(submission=pros, claim_type="FACTUAL",
                             claim_text="The accused was at the market at 9 pm.")
    b = Claim.objects.create(submission=defe, claim_type="FACTUAL",
                             claim_text="The accused was in Jaipur that evening.")
    return synthetic_case, a, b


class TestJudge:
    @pytest.mark.parametrize("label,flag", [
        ("DIRECT_CONTRADICTION", True), ("POSSIBLE_INCONSISTENCY", True),
        ("CONSISTENT", False), ("DIFFERENT_CONTEXT", False), ("INSUFFICIENT_INFORMATION", False),
    ])
    def test_label_decides_the_flag(self, claims, label, flag):
        from apps.submissions.services import judge_claim_pair
        case, a, b = claims
        # Passages present even for non-contradictions: the label, not the passages, decides
        v = judge_claim_pair(a, b, case, FakeAdapter({
            "relationship": label.lower(), "passage_a": "x", "passage_b": "y",
            "ai_explanation": "e", "severity": "high"}))
        assert v["label"] == label and v["is_contradiction"] is flag and v["severity"] == "HIGH"

    def test_old_response_format_falls_back(self, claims):
        from apps.submissions.services import judge_claim_pair
        case, a, b = claims
        v = judge_claim_pair(a, b, case, FakeAdapter({"passage_a": "x", "passage_b": "y",
                                                       "ai_explanation": "differs"}))
        assert v["is_contradiction"] and v["label"] == "POSSIBLE_INCONSISTENCY"
        v = judge_claim_pair(a, b, case, FakeAdapter({
            "passage_a": "", "passage_b": "", "ai_explanation": "No material contradiction detected."}))
        assert not v["is_contradiction"] and v["label"] == "INSUFFICIENT_INFORMATION"

    def test_empty_or_bad_response(self, claims):
        from apps.submissions.services import judge_claim_pair
        case, a, b = claims
        v = judge_claim_pair(a, b, case, FakeAdapter({}))
        assert v["is_contradiction"] is False and v["severity"] == "MEDIUM"


class TestDatasetRecording:
    def test_example_is_recorded_once_with_ai_label(self, claims):
        from apps.datasets.models import ContradictionExample
        from apps.submissions.services import record_contradiction_example
        case, a, b = claims
        verdict = {"label": "CONSISTENT", "is_contradiction": False, "passage_a": "",
                   "passage_b": "", "explanation": "agree", "severity": "LOW"}
        record_contradiction_example(case, a, b, verdict)
        record_contradiction_example(case, b, a, verdict)       # same pair, other order
        (ex,) = ContradictionExample.objects.all()
        assert ex.relationship_label == ex.ai_relationship_label == "CONSISTENT"
        assert ex.is_ai_generated and ex.reviewer_status == "UNREVIEWED"
        assert ex.explanation.startswith("AI-GENERATED")

    def test_detector_flags_only_contradictions_and_records_all(self, claims, monkeypatch):
        from apps.datasets.models import ContradictionExample
        from apps.submissions import services
        from apps.submissions.models import ContradictionFlag
        case, a, b = claims
        monkeypatch.setattr("ai.llm.base_adapter.get_adapter",
                            lambda: FakeAdapter({"relationship": "DIFFERENT_CONTEXT",
                                                 "passage_a": "x", "passage_b": "y"}))
        assert services._detect_contradictions(b.submission, [(b, {})]) == 0
        assert ContradictionFlag.objects.count() == 0
        assert ContradictionExample.objects.count() == 1
        # Already judged: a second run does not call the model again
        monkeypatch.setattr("ai.llm.base_adapter.get_adapter",
                            lambda: FakeAdapter({"relationship": "DIRECT_CONTRADICTION"}))
        assert services._detect_contradictions(b.submission, [(b, {})]) == 0


class TestReviewApi:
    def _example(self, case):
        from apps.datasets.models import ContradictionExample
        return ContradictionExample.objects.create(
            case_id=case.id, text_a="a", text_b="b", relationship_label="CONSISTENT",
            ai_relationship_label="CONSISTENT", is_ai_generated=True)

    def test_reviewer_corrects_label_and_ai_label_is_kept(self, reviewer_client, synthetic_case):
        ex = self._example(synthetic_case)
        r = reviewer_client.patch(f"/api/datasets/contradictions/{ex.id}/",
                                  {"relationship_label": "DIRECT_CONTRADICTION",
                                   "reviewer_status": "REVIEWED",
                                   "ai_relationship_label": "DIRECT_CONTRADICTION"}, format="json")
        assert r.status_code == 200
        ex.refresh_from_db()
        assert ex.relationship_label == "DIRECT_CONTRADICTION"
        assert ex.ai_relationship_label == "CONSISTENT"          # read-only
        assert ex.reviewed_by is not None and ex.reviewed_at is not None

    def test_research_account_cannot_edit(self, research_client, synthetic_case):
        ex = self._example(synthetic_case)
        r = research_client.patch(f"/api/datasets/contradictions/{ex.id}/",
                                  {"reviewer_status": "REVIEWED"}, format="json")
        assert r.status_code == 403
