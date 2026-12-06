import logging

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


class HealthRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def is_reachable(self) -> bool:
        """DB에 SELECT 1을 보내 연결되는지 본다."""
        try:
            self.db.execute(text("SELECT 1"))
        except SQLAlchemyError:
            logger.warning("DB health check failed", exc_info=True)
            return False
        return True
