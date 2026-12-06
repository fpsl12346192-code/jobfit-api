from functools import lru_cache

from app.config import get_settings
from app.llm.base import LLMClient


@lru_cache
def get_llm_client() -> LLMClient:
    """.env의 LLM_PROVIDER에 따라 클라이언트를 하나 만들어 재사용한다."""
    settings = get_settings()
    if settings.llm_provider == "anthropic":
        from app.llm.anthropic_client import AnthropicLLMClient

        api_key = settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else None
        return AnthropicLLMClient(
            model=settings.anthropic_model,
            api_key=api_key,
            timeout=settings.llm_timeout_seconds,
        )

    from app.llm.mock_client import MockLLMClient

    return MockLLMClient()
