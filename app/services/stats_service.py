from app.repositories.stats_repository import StatsRepository
from app.schemas import SkillStat


class StatsService:
    def __init__(self, repository: StatsRepository) -> None:
        self.repository = repository

    def top_skills(self, limit: int) -> list[SkillStat]:
        return [SkillStat(**row) for row in self.repository.top_skills(limit)]
