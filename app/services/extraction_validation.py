"""LLM 추출 결과를 원문과 대조하는 검증 규칙.

하나라도 걸리면 공고는 needs_review로 저장되고, 걸린 이유는 extraction_issues에 남는다.
"""

import re
from dataclasses import dataclass

from app.models import IssueType
from app.schemas import ExtractionResult
from app.skill_catalog import normalize_skill, skill_mentioned

_DETAIL_MAX_LENGTH = 500  # extraction_issues.detail 열 길이


@dataclass(frozen=True)
class Issue:
    issue_type: IssueType
    field_name: str
    detail: str


# 1. 원문에 없는 기술이 추출됐는가 (환각)
def check_hallucinated_skills(text: str, result: ExtractionResult) -> list[Issue]:
    issues = []
    for field_name, skills in (
        ("required_skills", result.required_skills),
        ("preferred_skills", result.preferred_skills),
    ):
        for name in skills:
            if not skill_mentioned(text, name):
                issues.append(Issue(IssueType.HALLUCINATED_SKILL, field_name, f"원문에 '{name}' 없음"))
    return issues


# 2. 경력 숫자가 원문에 실제로 있는가
# "3년", "3~5년", "3 years" 같은 표기에서 숫자를 모은다. "2026년"의 "26"은 앞에 숫자가 있어 제외된다.
_CAREER_NUMBER = re.compile(
    r"(?<!\d)(\d{1,2})\s*(?:[~\-–]\s*(\d{1,2})\s*)?(?:년|years?|yrs?)",
    re.IGNORECASE,
)
_ENTRY_LEVEL_WORDS = ("신입",)


def career_numbers_in(text: str) -> set[int]:
    numbers: set[int] = set()
    for match in _CAREER_NUMBER.finditer(text):
        numbers.add(int(match.group(1)))
        if match.group(2):
            numbers.add(int(match.group(2)))
    return numbers


def check_career(text: str, result: ExtractionResult) -> list[Issue]:
    numbers = career_numbers_in(text)
    issues = []

    # 최소 경력 0은 "신입·무관·언급 없음"을 뜻하는 기본값이라 근거 숫자를 요구하지 않는다.
    if result.career_min_years > 0 and result.career_min_years not in numbers:
        issues.append(
            Issue(
                IssueType.CAREER_NOT_IN_SOURCE,
                "career_min_years",
                f"원문에 경력 '{result.career_min_years}년'이 없음",
            )
        )

    max_years = result.career_max_years
    if max_years is not None:
        has_basis = (
            any(word in text for word in _ENTRY_LEVEL_WORDS) if max_years == 0 else max_years in numbers
        )
        if not has_basis:
            issues.append(
                Issue(
                    IssueType.CAREER_NOT_IN_SOURCE,
                    "career_max_years",
                    f"원문에 경력 '{max_years}년'이 없음",
                )
            )
    return issues


# 3. 필수 항목(회사명, 직무명)이 비어 있지 않은가
def check_required_fields(result: ExtractionResult) -> list[Issue]:
    issues = []
    if not result.company_name.strip():
        issues.append(Issue(IssueType.MISSING_REQUIRED_FIELD, "company_name", "회사명이 비어 있음"))
    if not result.title.strip():
        issues.append(Issue(IssueType.MISSING_REQUIRED_FIELD, "title", "직무명이 비어 있음"))
    return issues


# 4. 같은 기술이 필수와 우대에 동시에 들어가지 않았는가 (별칭은 같은 기술로 본다)
def check_duplicate_skill_types(result: ExtractionResult) -> list[Issue]:
    required = {normalize_skill(name) for name in result.required_skills}
    duplicates = dict.fromkeys(
        normalize_skill(name) for name in result.preferred_skills if normalize_skill(name) in required
    )
    return [
        Issue(IssueType.DUPLICATE_SKILL_TYPE, "preferred_skills", f"'{skill}'이(가) 필수와 우대에 모두 있음")
        for skill in duplicates
    ]


def validate_extraction(text: str, result: ExtractionResult) -> list[Issue]:
    """모든 검증 규칙을 돌려 걸린 문제를 돌려준다. 같은 문제는 한 번만 담는다."""
    issues = [
        *check_required_fields(result),
        *check_hallucinated_skills(text, result),
        *check_career(text, result),
        *check_duplicate_skill_types(result),
    ]
    unique = dict.fromkeys(
        Issue(issue.issue_type, issue.field_name, issue.detail[:_DETAIL_MAX_LENGTH]) for issue in issues
    )
    return list(unique)
