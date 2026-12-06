"""LLM 클라이언트 공통 부분: 응답 파싱과 형식 오류 시 1번 재시도."""

import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass

from pydantic import ValidationError

from app.schemas import ExtractionResult

logger = logging.getLogger(__name__)


class LLMError(Exception):
    """LLM 호출이 실패해 추출 결과를 얻지 못했다."""


class LLMTimeoutError(LLMError):
    """LLM이 제한 시간 안에 답하지 않았다."""


class LLMFormatError(LLMError):
    """LLM 응답이 JSON이 아니거나 ExtractionResult 형식에 맞지 않는다."""


@dataclass(frozen=True)
class RawCompletion:
    """LLM 호출 한 번의 결과."""

    text: str
    input_tokens: int
    output_tokens: int
    model_name: str


@dataclass(frozen=True)
class ExtractionOutcome:
    """추출 성공 결과. 토큰 수는 재시도한 호출까지 합친 값이다."""

    result: ExtractionResult
    raw_response: str
    input_tokens: int
    output_tokens: int
    model_name: str
    prompt_version: str
    llm_calls: int


_CODE_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)


def parse_extraction(raw_text: str) -> ExtractionResult:
    text = raw_text.strip()
    fenced = _CODE_FENCE.match(text)
    if fenced:
        text = fenced.group(1)
    try:
        return ExtractionResult.model_validate_json(text)
    except ValidationError as exc:
        raise LLMFormatError(f"LLM 응답 형식 오류: {exc.error_count()}건 - {exc.errors()[0]['msg']}") from exc


class LLMClient(ABC):
    prompt_version: str
    max_format_retries: int = 1

    @abstractmethod
    def _complete(self, posting_text: str) -> RawCompletion:
        """공고 원문을 보내고 응답 텍스트를 받는다. 실패하면 LLMError를 던진다."""

    def extract(self, posting_text: str) -> ExtractionOutcome:
        input_tokens = 0
        output_tokens = 0
        last_error: LLMFormatError | None = None

        for call_no in range(1, self.max_format_retries + 2):
            raw = self._complete(posting_text)
            input_tokens += raw.input_tokens
            output_tokens += raw.output_tokens
            try:
                result = parse_extraction(raw.text)
            except LLMFormatError as exc:
                last_error = exc
                logger.warning("LLM 응답 형식 오류 (%d번째 호출): %s", call_no, exc)
                continue
            return ExtractionOutcome(
                result=result,
                raw_response=raw.text,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                model_name=raw.model_name,
                prompt_version=self.prompt_version,
                llm_calls=call_no,
            )

        raise LLMFormatError(
            f"재시도 후에도 LLM 응답 형식이 맞지 않습니다: {last_error}"
        ) from last_error
