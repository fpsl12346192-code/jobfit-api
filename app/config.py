from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """환경 변수와 .env에서 읽는 설정. 비밀 값은 코드에 기본값을 두지 않는다."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str

    # "mock": API 키 없이 규칙 기반으로 추출(테스트·데모용), "anthropic": Claude API 호출
    llm_provider: Literal["mock", "anthropic"] = "mock"
    # 비워 두면 Anthropic SDK가 ANTHROPIC_API_KEY 환경 변수나 `ant auth login` 프로필을 찾아 쓴다.
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-haiku-5-5"
    llm_timeout_seconds: float = 30.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
