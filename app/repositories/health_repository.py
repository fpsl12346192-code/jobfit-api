from sqlalchemy import text
from sqlalchemy.orm import Session


class HealthRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def ping(self) -> None:
        """DB에 연결할 수 없으면 SQLAlchemyError를 던진다."""
        self.db.execute(text("SELECT 1"))
