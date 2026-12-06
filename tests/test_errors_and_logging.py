"""오류 응답 형식과 로그 테스트. DB 대신 가짜 Repository를 써서 PostgreSQL 없이 돈다."""

import logging
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.llm.base import LLMClient, LLMTimeoutError
from app.main import app
from app.routers.postings import get_posting_service
from app.services.posting_service import PostingService
from tests.helpers import ScriptedClient, read_sample

SECRET_LINE = "이 문장은-로그에-남으면-안-되는-원문입니다"


class EmptyPostingRepository:
    """공고가 하나도 없는 저장소."""

    def find_id_by_source_hash(self, source_hash: str) -> int | None:
        return None

    def get_posting(self, posting_id: int):
        return None


@pytest.fixture
def api() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def use_llm(llm: LLMClient) -> None:
    app.dependency_overrides[get_posting_service] = lambda: PostingService(EmptyPostingRepository(), llm)


def assert_error(response, status_code: int, code: str) -> None:
    assert response.status_code == status_code
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == code
    assert body["error"]["message"]


def test_missing_posting_returns_404_in_common_format(api: TestClient) -> None:
    use_llm(ScriptedClient([]))

    response = api.get("/postings/999")

    assert_error(response, 404, "not_found")
    assert "999" in response.json()["error"]["message"]
    assert_error(api.patch("/postings/999/approve"), 404, "not_found")


def test_unknown_path_returns_404_in_common_format(api: TestClient) -> None:
    assert_error(api.get("/no-such-path"), 404, "not_found")


def test_invalid_input_returns_422_in_common_format(api: TestClient) -> None:
    use_llm(ScriptedClient([]))

    assert_error(api.post("/postings/extract", json={"text": "   "}), 422, "validation_error")
    assert_error(api.post("/postings/extract", json={}), 422, "validation_error")
    assert_error(api.get("/postings/abc"), 422, "validation_error")


def test_422_does_not_echo_input(api: TestClient) -> None:
    response = api.post("/profiles", json={"name": SECRET_LINE, "career_years": -1, "skills": []})

    assert_error(response, 422, "validation_error")
    assert SECRET_LINE not in response.text


def test_llm_format_failure_returns_502(api: TestClient) -> None:
    llm = ScriptedClient(["JSON 아님", "여전히 JSON 아님"])
    use_llm(llm)

    response = api.post("/postings/extract", json={"text": read_sample("posting_1_backend.txt")})

    assert_error(response, 502, "llm_failed")
    assert llm.calls == 2  # 형식 오류는 1번 재시도한다


def test_llm_timeout_returns_502(api: TestClient) -> None:
    use_llm(ScriptedClient([LLMTimeoutError("LLM이 30초 안에 답하지 않았습니다")]))

    response = api.post("/postings/extract", json={"text": read_sample("posting_1_backend.txt")})

    assert_error(response, 502, "llm_failed")
    assert "30초" in response.json()["error"]["message"]


def test_request_log_has_method_path_status_and_time(api: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    use_llm(ScriptedClient([]))

    with caplog.at_level(logging.INFO, logger="app.request"):
        api.get("/postings/999", params={"q": "secret-query"})

    [record] = [r for r in caplog.records if r.name == "app.request"]
    assert record.levelno == logging.INFO
    message = record.getMessage()
    assert message.startswith("GET /postings/999 404 ")
    assert message.endswith("ms")
    assert "secret-query" not in message


def test_llm_log_has_model_tokens_and_time_but_not_source_text(caplog: pytest.LogCaptureFixture) -> None:
    from tests.helpers import VALID_JSON

    text = read_sample("posting_1_backend.txt") + "\n" + SECRET_LINE
    llm = ScriptedClient(["JSON 아님", VALID_JSON])

    with caplog.at_level(logging.INFO, logger="app.llm"):
        llm.extract(text)

    calls = [r.getMessage() for r in caplog.records if r.getMessage().startswith("LLM 호출 model=")]
    assert len(calls) == 2
    assert "model=fake-model" in calls[0]
    assert "input_tokens=10" in calls[0] and "output_tokens=5" in calls[0]
    assert "elapsed_ms=" in calls[0]
    assert all(SECRET_LINE not in r.getMessage() for r in caplog.records)
