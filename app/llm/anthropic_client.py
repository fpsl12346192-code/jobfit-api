"""Claude API로 채용공고를 추출하는 클라이언트."""

import anthropic

from app.llm.base import LLMClient, LLMError, LLMTimeoutError, RawCompletion
from app.llm.prompt import EXTRACTION_JSON_SCHEMA, PROMPT_VERSION, SYSTEM_PROMPT, build_user_message

# 안전 분류기가 요청을 거절하면 API가 같은 호출 안에서 다른 모델로 다시 처리한다(서버 측 fallback, 베타).
_FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicLLMClient(LLMClient):
    prompt_version = PROMPT_VERSION

    def __init__(self, model: str, api_key: str | None, timeout: float) -> None:
        # 형식 오류 재시도는 LLMClient.extract가 1번만 한다. SDK 자동 재시도는 꺼서
        # 호출 한 번이 timeout(기본 30초)을 넘지 않게 한다.
        options: dict = {"timeout": timeout, "max_retries": 0}
        if api_key:
            options["api_key"] = api_key
        self._client = anthropic.Anthropic(**options)
        self._model = model
        self.model_name = model
        self._timeout = timeout

    def _complete(self, posting_text: str) -> RawCompletion:
        try:
            response = self._client.beta.messages.create(
                model=self._model,
                max_tokens=16000,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": build_user_message(posting_text)}],
                output_config={
                    "effort": "low",
                    "format": {"type": "json_schema", "schema": EXTRACTION_JSON_SCHEMA},
                },
                betas=[_FALLBACK_BETA],
                fallbacks="default",
            )
        except anthropic.APITimeoutError as exc:
            raise LLMTimeoutError(f"LLM이 {self._timeout:g}초 안에 답하지 않았습니다") from exc
        except anthropic.AuthenticationError as exc:
            raise LLMError("LLM API 인증에 실패했습니다. API 키나 로그인 상태를 확인하세요") from exc
        except anthropic.RateLimitError as exc:
            raise LLMError("LLM API 요청 한도를 넘었습니다. 잠시 후 다시 시도하세요") from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"LLM API 오류 (HTTP {exc.status_code})") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError("LLM API에 연결할 수 없습니다") from exc
        except anthropic.AnthropicError as exc:
            raise LLMError("LLM API 호출에 실패했습니다") from exc
        except TypeError as exc:
            # API 키도 로그인 프로필도 없으면 SDK가 요청 직전에 TypeError를 던진다.
            if "authentication" not in str(exc):
                raise
            raise LLMError("LLM API 인증 정보가 없습니다. API 키나 로그인 상태를 확인하세요") from exc

        if response.stop_reason == "refusal":
            raise LLMError("LLM이 이 요청을 처리하지 않았습니다(refusal)")

        # max_tokens로 잘린 응답은 JSON이 깨져 있으므로 파싱 단계에서 형식 오류로 처리되어 재시도된다.
        text = "".join(block.text for block in response.content if block.type == "text")
        return RawCompletion(
            text=text,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            model_name=response.model,
        )
