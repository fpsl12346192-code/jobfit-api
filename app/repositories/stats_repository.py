from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.engine import RowMapping
from sqlalchemy.orm import Session

# approved 공고에서 많이 요구하는 기술 순위. 설명은 docs/QUERIES.md "2. 기술 수요 순위"에 있다.
SKILL_STATS_SQL = text(
    """
SELECT
    s.name                                                         AS skill,
    COUNT(*)                                                       AS posting_count,
    COUNT(*) FILTER (WHERE jps.requirement_type = 'required')      AS required_count,
    COUNT(*) FILTER (WHERE jps.requirement_type = 'preferred')     AS preferred_count
FROM job_postings jp
JOIN job_posting_skills jps ON jps.posting_id = jp.posting_id
JOIN skills s               ON s.skill_id = jps.skill_id
WHERE jp.status = 'approved'
GROUP BY s.skill_id, s.name
ORDER BY posting_count DESC, required_count DESC, s.name
LIMIT :limit
"""
)


class StatsRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def top_skills(self, limit: int) -> Sequence[RowMapping]:
        return self.db.execute(SKILL_STATS_SQL, {"limit": limit}).mappings().all()
