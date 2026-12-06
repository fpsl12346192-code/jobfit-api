import json
from pathlib import Path

from app.llm.base import LLMClient, LLMError, RawCompletion
from app.llm.mock_client import MockLLMClient
from app.schemas import ExtractionResult

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples"

VALID_JSON = json.dumps(
    {
        "company_name": "테스트회사",
        "title": "백엔드 개발자",
        "location": None,
        "career_min_years": 0,
        "career_max_years": None,
        "required_skills": ["Python"],
        "preferred_skills": [],
        "summary": ["한 줄", "두 줄", "세 줄"],
    },
    ensure_ascii=False,
)


def read_sample(name: str) -> str:
    return (SAMPLES_DIR / name).read_text(encoding="utf-8")


def post_sample(client, name: str):
    """samples/의 공고를 POST /postings/extract로 보낸다."""
    return client.post("/postings/extract", json={"text": read_sample(name)})


def make_result(**overrides) -> ExtractionResult:
    data = {
        "company_name": "테스트회사",
        "title": "백엔드 개발자",
        "location": "서울",
        "career_min_years": 0,
        "career_max_years": None,
        "required_skills": [],
        "preferred_skills": [],
        "summary": ["첫째", "둘째", "셋째"],
    }
    data.update(overrides)
    return ExtractionResult.model_validate(data)


class ScriptedClient(LLMClient):
    """정해 둔 응답(문자열) 또는 예외를 차례로 돌려주는 가짜 클라이언트."""

    prompt_version = "test"
    model_name = "fake-model"

    def __init__(self, replies: list[str | LLMError]) -> None:
        self.replies = list(replies)
        self.calls = 0

    def _complete(self, posting_text: str) -> RawCompletion:
        self.calls += 1
        reply = self.replies.pop(0)
        if isinstance(reply, LLMError):
            raise reply
        return RawCompletion(reply, input_tokens=10, output_tokens=5, model_name=self.model_name)


class HallucinatingMockClient(MockLLMClient):
    """mock 추출 결과에 원문에 없는 기술(kubernetes)을 필수 기술로 끼워 넣는다."""

    def _complete(self, posting_text: str) -> RawCompletion:
        raw = super()._complete(posting_text)
        payload = json.loads(raw.text)
        payload["required_skills"].append("Kubernetes")
        return RawCompletion(
            json.dumps(payload, ensure_ascii=False), raw.input_tokens, raw.output_tokens, raw.model_name
        )
