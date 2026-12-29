"""
tests/test_citation_rules.py
─────────────────────────────
Citation checking in submissions:
  * a cited sub-section such as "115(2)" is checked against the section "115";
  * provisions named in the submission text are saved even if the LLM missed them.

Run:
    pytest tests/test_citation_rules.py -v
"""

import pytest


@pytest.fixture
def bns(db):
    from apps.legal_sources.models import Act
    return Act.objects.create(code="BNS", full_name="Bharatiya Nyaya Sanhita", year=2023,
                              source_url="https://example.com/bns")


@pytest.fixture
def sections(bns):
    from apps.legal_sources.models import Section, VerificationStatus
    out = {}
    for num, heading in (("115", "Voluntarily causing hurt"), ("303", "Theft")):
        out[num] = Section.objects.create(
            act=bns, section_number=num, heading=heading,
            statutory_text=f"Statutory text of section {num}.",
            verification_status=VerificationStatus.EXTRACTED,
        )
    return out


def _submission(synthetic_case, user, summary):
    from apps.submissions.models import Submission, SubmissionParty, SubmissionType
    return Submission.objects.create(
        case=synthetic_case, party=SubmissionParty.PROSECUTION,
        submission_type=SubmissionType.WRITTEN_SUBMISSION, title="t",
        filed_date="2024-05-10", stage="CHARGE_FRAMING", summary=summary, filed_by=user,
    )


class TestSectionLookup:
    def test_base_number(self):
        from apps.submissions.services import _base_section_number
        assert _base_section_number("115(2)(a)") == "115"
        assert _base_section_number("64A") == "64A"
        assert _base_section_number("303") == "303"
        assert _base_section_number("") == ""

    def test_exact_number_is_found(self, sections):
        from apps.submissions.services import _find_section
        assert _find_section("BNS", "303").id == sections["303"].id

    def test_subsection_citation_falls_back_to_the_section(self, sections):
        from apps.submissions.services import _find_section
        assert _find_section("BNS", "115(2)").id == sections["115"].id

    def test_unknown_section_is_not_found(self, sections):
        from apps.submissions.services import _find_section
        assert _find_section("BNS", "999") is None
        assert _find_section("BNSS", "303") is None


class TestModelCitationFormats:
    def test_string_citations_are_parsed(self):
        from apps.submissions.services import _normalise_citations
        out = _normalise_citations(["Section 303 BNS", {"act_code": "BNS", "section_number": "115"}])
        assert [(c["act_code"], c["section_number"]) for c in out] == [("BNS", "303"), ("BNS", "115")]

    def test_single_string_and_junk(self):
        from apps.submissions.services import _normalise_citations
        assert _normalise_citations("u/s 118 BNSS")[0]["act_code"] == "BNSS"
        assert _normalise_citations(["no section here", "", None, 5]) == []

    def test_string_citation_does_not_abort_the_step(self, sections, synthetic_case, prosecution_user):
        from apps.submissions.services import _verify_and_save_citations
        sub = _submission(synthetic_case, prosecution_user, "Charged under Section 303 BNS.")
        claims_data = [{"claim_text": "x", "citations": ["Section 115 BNS"]}, "a bare string claim"]
        n = _verify_and_save_citations(sub, [], claims_data)
        assert {c.section_number for c in sub.citations.all()} == {"115", "303"}
        assert n == 2


class TestRuleBasedCitations:
    def test_provision_in_text_is_saved_and_verified(self, sections, synthetic_case, prosecution_user):
        from apps.submissions.models import CitationVerificationStatus
        from apps.submissions.services import _save_rule_based_citations
        sub = _submission(synthetic_case, prosecution_user,
                          "The accused is charged under Section 115(2) BNS and Section 303 BNS.")
        assert _save_rule_based_citations(sub, set()) == 2
        by_sec = {c.section_number: c for c in sub.citations.all()}
        assert set(by_sec) == {"115(2)", "303"}
        assert all(c.verification_status == CitationVerificationStatus.VERIFIED_EXISTS
                   for c in by_sec.values())
        assert by_sec["115(2)"].verified_section_id == sections["115"].id
        assert all(c.ai_extracted is False for c in by_sec.values())

    def test_unknown_section_is_flagged_not_found(self, sections, synthetic_case, prosecution_user):
        from apps.submissions.models import CitationVerificationStatus
        from apps.submissions.services import _save_rule_based_citations
        sub = _submission(synthetic_case, prosecution_user, "Relies on Section 999 BNS.")
        _save_rule_based_citations(sub, set())
        (c,) = sub.citations.all()
        assert c.verification_status == CitationVerificationStatus.NOT_FOUND

    def test_already_reported_citation_is_not_duplicated(self, sections, synthetic_case, prosecution_user):
        from apps.submissions.services import _save_rule_based_citations
        sub = _submission(synthetic_case, prosecution_user, "Section 303 BNS applies.")
        assert _save_rule_based_citations(sub, {("BNS", "303")}) == 0
        assert sub.citations.count() == 0

    def test_acts_outside_the_knowledge_base_are_skipped(self, sections, synthetic_case, prosecution_user):
        from apps.submissions.services import _save_rule_based_citations
        sub = _submission(synthetic_case, prosecution_user,
                          "Earlier law: Section 379 IPC; also Article 21 of the Constitution.")
        assert _save_rule_based_citations(sub, set()) == 0

    def test_provision_without_an_act_is_skipped(self, sections, synthetic_case, prosecution_user):
        from apps.submissions.services import _save_rule_based_citations
        sub = _submission(synthetic_case, prosecution_user, "Section 303 applies here.")
        assert _save_rule_based_citations(sub, set()) == 0
