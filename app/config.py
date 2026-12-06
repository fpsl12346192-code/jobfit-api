from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """환경 변수와 .env에서 읽는 설정. 비밀 값은 코드에 기본값을 두지 않는다."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str


@lru_cache
def get_settings() -> Settings:
    return Settings()
