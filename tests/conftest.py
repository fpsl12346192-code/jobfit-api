import os
from collections.abc import Iterator

import pytest

# app.db는 import 시점에 엔진을 만든다(연결은 하지 않음). .env가 없어도 테스트가 import되도록 기본값을 둔다.
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://test:test@localhost:5432/test")
# 테스트는 항상 mock LLM을 쓴다(.env의 LLM_PROVIDER와 무관하게).
os.environ["LLM_PROVIDER"] = "mock"

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import models  # noqa: E402, F401  표를 metadata에 등록
from app.db import Base  # noqa: E402


@pytest.fixture
def db_session() -> Iterator[Session]:
    """TEST_DATABASE_URL의 빈 DB에 표를 만들고, 테스트가 끝나면 지운다.

    운영 DB를 지우지 않도록 DATABASE_URL과는 다른 테스트 전용 DB를 쓴다.
    """
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL이 없어 DB 통합 테스트를 건너뜁니다")

    engine = create_engine(url)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    Base.metadata.drop_all(engine)
    engine.dispose()
