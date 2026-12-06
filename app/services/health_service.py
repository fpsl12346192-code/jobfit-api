import logging
from typing import Protocol

from sqlalchemy.exc import SQLAlchemyError

from app.schemas import HealthResponse

logger = logging.getLogger(__name__)


class Pingable(Protocol):
    def ping(self) -> None: ...


class HealthService:
    def __init__(self, repository: Pingable) -> None:
        self.repository = repository

    def check(self) -> HealthResponse:
        try:
            self.repository.ping()
        except SQLAlchemyError:
            logger.warning("DB health check failed", exc_info=True)
            return HealthResponse(status="degraded", database="unavailable")
        return HealthResponse(status="ok", database="ok")
