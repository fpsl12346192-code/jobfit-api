from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.main import app
from app.routers.health import get_health_service
from app.services.health_service import HealthService


class FakeRepository:
    def __init__(self, fail: bool) -> None:
        self.fail = fail

    def ping(self) -> None:
        if self.fail:
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_health_ok_when_db_reachable(client: TestClient) -> None:
    app.dependency_overrides[get_health_service] = lambda: HealthService(FakeRepository(fail=False))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_503_when_db_unreachable(client: TestClient) -> None:
    app.dependency_overrides[get_health_service] = lambda: HealthService(FakeRepository(fail=True))

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": "unavailable"}
