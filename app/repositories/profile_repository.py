from collections.abc import Sequence

from sqlalchemy import select, text
from sqlalchemy.engine import RowMapping
from sqlalchemy.orm import Session, selectinload

from app.models import CandidateProfile, ProfileSkill
from app.repositories.skill_repository import get_or_create_skills

# 프로필 하나와 approved 공고 전체의 매칭 점수를 SQL 한 번으로 계산한다.
# 설명은 docs/QUERIES.md "1. 프로필-공고 매칭"에 있다. SQL을 바꾸면 문서도 함께 고친다.
MATCHES_SQL = text(
    """
WITH me AS (
    SELECT profile_id, experience_years
    FROM candidate_profiles
    WHERE profile_id = :profile_id
),
my_skills AS (
    SELECT skill_id
    FROM profile_skills
    WHERE profile_id = :profile_id
),
skill_match AS (
    SELECT
        jps.posting_id,
        COUNT(*)           FILTER (WHERE jps.requirement_type = 'required')  AS required_total,
        COUNT(ms.skill_id) FILTER (WHERE jps.requirement_type = 'required')  AS required_matched,
        COUNT(*)           FILTER (WHERE jps.requirement_type = 'preferred') AS preferred_total,
        COUNT(ms.skill_id) FILTER (WHERE jps.requirement_type = 'preferred') AS preferred_matched,
        array_agg(s.name ORDER BY s.name)
            FILTER (WHERE ms.skill_id IS NOT NULL)                                  AS matched_skills,
        array_agg(s.name ORDER BY s.name)
            FILTER (WHERE jps.requirement_type = 'required' AND ms.skill_id IS NULL) AS missing_required_skills
    FROM job_postings jp
    JOIN job_posting_skills jps ON jps.posting_id = jp.posting_id
    JOIN skills s               ON s.skill_id = jps.skill_id
    LEFT JOIN my_skills ms      ON ms.skill_id = jps.skill_id
    WHERE jp.status = 'approved'
    GROUP BY jps.posting_id
),
scored AS (
    SELECT
        jp.posting_id,
        c.name                                   AS company_name,
        jp.title,
        jp.location,
        jp.min_experience_years,
        jp.max_experience_years,
        COALESCE(sm.required_total, 0)           AS required_total,
        COALESCE(sm.required_matched, 0)         AS required_matched,
        COALESCE(sm.preferred_total, 0)          AS preferred_total,
        COALESCE(sm.preferred_matched, 0)        AS preferred_matched,
        COALESCE(sm.matched_skills, '{}')        AS matched_skills,
        COALESCE(sm.missing_required_skills, '{}') AS missing_required_skills,
        CASE WHEN COALESCE(sm.required_total, 0) = 0 THEN 70.0
             ELSE 70.0 * sm.required_matched / sm.required_total
        END                                      AS required_score,
        CASE WHEN COALESCE(sm.preferred_total, 0) = 0 THEN 20.0
             ELSE 20.0 * sm.preferred_matched / sm.preferred_total
        END                                      AS preferred_score,
        CASE WHEN me.experience_years >= jp.min_experience_years
              AND (jp.max_experience_years IS NULL OR me.experience_years <= jp.max_experience_years)
             THEN 10.0 ELSE 0.0
        END                                      AS career_score
    FROM job_postings jp
    CROSS JOIN me
    JOIN companies c          ON c.company_id = jp.company_id
    LEFT JOIN skill_match sm  ON sm.posting_id = jp.posting_id
    WHERE jp.status = 'approved'
)
SELECT
    scored.*,
    ROUND(required_score + preferred_score + career_score, 1) AS score
FROM scored
ORDER BY score DESC, posting_id DESC
LIMIT :limit
"""
)


class ProfileRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create_profile(self, name: str, career_years: int, skill_names: list[str]) -> CandidateProfile:
        skills = get_or_create_skills(self.db, skill_names)
        profile = CandidateProfile(
            display_name=name,
            experience_years=career_years,
            skills=[ProfileSkill(skill=skills[skill_name]) for skill_name in dict.fromkeys(skill_names)],
        )
        self.db.add(profile)
        self.db.flush()
        return profile

    def get_profile(self, profile_id: int) -> CandidateProfile | None:
        query = (
            select(CandidateProfile)
            .where(CandidateProfile.profile_id == profile_id)
            .options(selectinload(CandidateProfile.skills).selectinload(ProfileSkill.skill))
            .execution_options(populate_existing=True)
        )
        return self.db.scalar(query)

    def exists(self, profile_id: int) -> bool:
        return self.db.scalar(
            select(CandidateProfile.profile_id).where(CandidateProfile.profile_id == profile_id)
        ) is not None

    def find_matches(self, profile_id: int, limit: int) -> Sequence[RowMapping]:
        return self.db.execute(MATCHES_SQL, {"profile_id": profile_id, "limit": limit}).mappings().all()

    def commit(self) -> None:
        self.db.commit()
