from typing import Protocol

from app.schemas import HealthResponse


class Pingable(Protocol):
    def is_reachable(self) -> bool: ...


class HealthService:
    def __init__(self, repository: Pingable) -> None:
        self.repository = repository

    def check(self) -> HealthResponse:
        if self.repository.is_reachable():
            return HealthResponse(status="ok", database="ok")
        return HealthResponse(status="degraded", database="unavailable")
