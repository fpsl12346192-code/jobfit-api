from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.repositories.stats_repository import StatsRepository
from app.schemas import SkillStat
from app.services.stats_service import StatsService

router = APIRouter(prefix="/stats", tags=["stats"])


def get_stats_service(db: Session = Depends(get_db)) -> StatsService:
    return StatsService(StatsRepository(db))


@router.get("/skills", response_model=list[SkillStat])
def top_skills(
    limit: int = Query(10, ge=1, le=100),
    service: StatsService = Depends(get_stats_service),
) -> list[SkillStat]:
    """approved 공고에서 많이 요구하는 기술 순위."""
    return service.top_skills(limit)
