import json

import pytest

from app.llm.base import LLMFormatError
from app.llm.mock_client import MockLLMClient
from app.services.extraction_validation import validate_extraction
from tests.helpers import VALID_JSON, ScriptedClient, read_sample


def test_valid_response_is_parsed_without_retry() -> None:
    client = ScriptedClient([VALID_JSON])
    outcome = client.extract("원문")
    assert client.calls == 1
    assert outcome.result.required_skills == ["Python"]


def test_code_fence_is_accepted() -> None:
    client = ScriptedClient([f"```json\n{VALID_JSON}\n```"])
    client.extract("원문")
    assert client.calls == 1


def test_format_error_is_retried_once_and_tokens_are_summed() -> None:
    client = ScriptedClient(["이건 JSON이 아님", VALID_JSON])
    outcome = client.extract("원문")
    assert client.calls == 2
    assert (outcome.input_tokens, outcome.output_tokens) == (20, 10)


def test_two_format_errors_raise() -> None:
    client = ScriptedClient(['{"company_name": "x"}', "not json"])
    with pytest.raises(LLMFormatError):
        client.extract("원문")
    assert client.calls == 2


def test_summary_must_have_three_lines() -> None:
    bad = json.loads(VALID_JSON) | {"summary": ["하나", "둘"]}
    client = ScriptedClient([json.dumps(bad, ensure_ascii=False)] * 2)
    with pytest.raises(LLMFormatError):
        client.extract("원문")


def test_mock_extracts_sample_1_cleanly() -> None:
    text = read_sample("posting_1_backend.txt")
    result = MockLLMClient().extract(text).result

    assert result.company_name == "샘플소프트"
    assert result.title == "백엔드 개발자"
    assert result.location == "서울 강남구"
    assert (result.career_min_years, result.career_max_years) == (3, 7)
    assert result.required_skills == ["python", "fastapi", "django", "postgresql"]
    assert result.preferred_skills == ["docker", "aws", "redis"]
    assert len(result.summary) == 3
    assert validate_extraction(text, result) == []


def test_mock_reads_korean_aliases_in_sample_2() -> None:
    text = read_sample("posting_2_data.txt")
    result = MockLLMClient().extract(text).result

    assert result.required_skills == ["python", "sql", "kafka"]
    assert result.preferred_skills == ["kubernetes", "airflow", "gcp", "aws"]
    assert (result.career_min_years, result.career_max_years) == (5, None)
    assert validate_extraction(text, result) == []


def test_sample_3_triggers_review_issues() -> None:
    text = read_sample("posting_3_needs_review.txt")
    result = MockLLMClient().extract(text).result

    issue_types = {issue.issue_type.value for issue in validate_extraction(text, result)}
    assert issue_types == {"missing_required_field", "duplicate_skill_type"}


def test_anthropic_client_without_credentials_raises_llm_error() -> None:
    from app.llm.anthropic_client import AnthropicLLMClient
    from app.llm.base import LLMError

    class NoCredentialsMessages:
        def create(self, **kwargs):
            raise TypeError("Could not resolve authentication method. Expected one of api_key ...")

    client = AnthropicLLMClient(model="claude-opus-5-5", api_key="test-key", timeout=30)
    client._client = type("Fake", (), {"beta": type("Beta", (), {"messages": NoCredentialsMessages()})()})()

    with pytest.raises(LLMError):
        client.extract("원문")
