from app.models import IssueType
from app.services.extraction_validation import (
    career_numbers_in,
    check_career,
    check_duplicate_skill_types,
    check_hallucinated_skills,
    check_required_fields,
    validate_extraction,
)
from tests.helpers import make_result


def test_hallucinated_skill_is_reported() -> None:
    text = "자격요건: Python, Docker 경험"
    result = make_result(required_skills=["Python", "Kubernetes"])

    issues = check_hallucinated_skills(text, result)

    assert len(issues) == 1
    assert issues[0].issue_type == IssueType.HALLUCINATED_SKILL
    assert issues[0].field_name == "required_skills"
    assert issues[0].detail == "원문에 'Kubernetes' 없음"


def test_alias_and_case_are_not_hallucination() -> None:
    text = "파이썬, 도커 경험"
    result = make_result(required_skills=["PYTHON"], preferred_skills=["docker"])
    assert check_hallucinated_skills(text, result) == []


def test_career_numbers_in_text() -> None:
    assert career_numbers_in("경력 3~5년, 2026년 입사") == {3, 5}


def test_career_must_appear_in_source() -> None:
    text = "경력: 3~5년"
    assert check_career(text, make_result(career_min_years=3, career_max_years=5)) == []

    issues = check_career(text, make_result(career_min_years=4, career_max_years=None))
    assert [(i.issue_type, i.field_name) for i in issues] == [
        (IssueType.CAREER_NOT_IN_SOURCE, "career_min_years")
    ]


def test_zero_min_career_needs_no_number() -> None:
    assert check_career("경력 무관", make_result(career_min_years=0)) == []


def test_required_fields_must_not_be_blank() -> None:
    issues = check_required_fields(make_result(company_name="", title="  "))
    assert {i.field_name for i in issues} == {"company_name", "title"}
    assert all(i.issue_type == IssueType.MISSING_REQUIRED_FIELD for i in issues)


def test_same_skill_in_required_and_preferred() -> None:
    result = make_result(required_skills=["Docker", "Python"], preferred_skills=["도커", "AWS"])
    issues = check_duplicate_skill_types(result)
    assert len(issues) == 1
    assert issues[0].issue_type == IssueType.DUPLICATE_SKILL_TYPE
    assert "docker" in issues[0].detail


def test_validate_extraction_deduplicates_issues() -> None:
    text = "Python 경험"
    result = make_result(required_skills=["Go", "Go"])
    issues = validate_extraction(text, result)
    assert len(issues) == 1
