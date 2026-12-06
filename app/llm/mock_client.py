"""API 키 없이 규칙 기반으로 동작하는 가짜 LLM. 테스트와 데모용.

다음과 같은 반정형 공고를 읽는다(samples/ 참고).

    회사명: ...
    포지션: ...
    근무지: ...
    경력: 3~7년 / 5년 이상 / 신입
    [자격요건]   ← 이 구역의 기술은 required_skills
    [우대사항]   ← 이 구역의 기술은 preferred_skills

원문을 그대로 옮기므로 환각은 만들지 않는다. 다만 원문에 같은 기술이 자격요건과 우대사항에 모두 있으면
양쪽에 그대로 넣는다(검증 4번 시연용).
"""

import json
import re

from app.llm.base import LLMClient, RawCompletion
from app.skill_catalog import find_skills


def _field(text: str, labels: str) -> str:
    match = re.search(rf"^\s*(?:{labels})\s*[:：]\s*(.+?)\s*$", text, re.MULTILINE)
    return match.group(1) if match else ""


def _parse_career(text: str) -> tuple[int, int | None]:
    source = _field(text, r"경력|경력\s*조건|경력\s*사항")
    if not source:
        return 0, None
    if match := re.search(r"(\d{1,2})\s*[~\-–]\s*(\d{1,2})\s*년", source):
        low, high = sorted((int(match.group(1)), int(match.group(2))))
        return low, high
    if match := re.search(r"(\d{1,2})\s*년\s*이상", source):
        return int(match.group(1)), None
    if match := re.search(r"(\d{1,2})\s*년\s*이하", source):
        return 0, int(match.group(1))
    return 0, None


def _is_header(line: str) -> bool:
    stripped = line.strip()
    if not stripped or stripped[0] in "-•*·":
        return False
    return stripped[0] in "[【■#" or stripped.endswith((":", "："))


def _section_kind(header: str) -> str:
    if "우대" in header:
        return "preferred"
    if any(word in header for word in ("자격", "필수", "요건")):
        return "required"
    return "other"


def _split_sections(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {"required": [], "preferred": [], "other": []}
    current = "other"
    for line in text.splitlines():
        if _is_header(line):
            current = _section_kind(line)
            continue
        sections[current].append(line)
    return {kind: "\n".join(lines) for kind, lines in sections.items()}


def _career_phrase(low: int, high: int | None) -> str:
    if high is None:
        return "경력 무관(신입 가능)" if low == 0 else f"경력 {low}년 이상"
    return f"경력 {low}~{high}년"


class MockLLMClient(LLMClient):
    prompt_version = "mock-rule-v1"
    model_name = "mock-rule-based"

    def _complete(self, posting_text: str) -> RawCompletion:
        company = _field(posting_text, r"회사명|회사|기업명")
        title = _field(posting_text, r"포지션|직무|모집\s*분야|채용\s*포지션")
        location = _field(posting_text, r"근무지|근무\s*지역|근무\s*위치") or None
        career_min, career_max = _parse_career(posting_text)

        sections = _split_sections(posting_text)
        if sections["required"].strip() or sections["preferred"].strip():
            required = find_skills(sections["required"])
            preferred = find_skills(sections["preferred"])
        else:
            required, preferred = find_skills(posting_text), []

        summary = [
            f"{company or '회사명 미기재'}에서 {title or '직무 미기재'} 포지션을 채용합니다.",
            f"{_career_phrase(career_min, career_max)}, 근무지는 {location or '미기재'}입니다.",
            f"필수 기술은 {', '.join(required) or '명시되지 않음'}, "
            f"우대 기술은 {', '.join(preferred) or '명시되지 않음'}입니다.",
        ]

        payload = {
            "company_name": company,
            "title": title,
            "location": location,
            "career_min_years": career_min,
            "career_max_years": career_max,
            "required_skills": required,
            "preferred_skills": preferred,
            "summary": summary,
        }
        return RawCompletion(
            text=json.dumps(payload, ensure_ascii=False),
            input_tokens=0,
            output_tokens=0,
            model_name=self.model_name,
        )
