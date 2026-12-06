from collections.abc import Mapping

from app.errors import NotFoundError
from app.models import CandidateProfile
from app.repositories.profile_repository import ProfileRepository
from app.schemas import MatchOut, ProfileCreate, ProfileMatchesResponse, ProfileOut, ScoreDetail
from app.skill_catalog import normalize_skill


class ProfileNotFoundError(NotFoundError):
    def __init__(self, profile_id: int) -> None:
        super().__init__(f"프로필 {profile_id}번이 없습니다")
        self.profile_id = profile_id


class ProfileService:
    def __init__(self, repository: ProfileRepository) -> None:
        self.repository = repository

    def create(self, data: ProfileCreate) -> ProfileOut:
        # 공고와 같은 규칙으로 기술 이름을 표준화해야 skill_id로 비교할 수 있다("파이썬" = "python").
        skill_names = list(dict.fromkeys(normalize_skill(name) for name in data.skills))
        profile = self.repository.create_profile(data.name, data.career_years, skill_names)
        self.repository.commit()
        return self.get(profile.profile_id)

    def get(self, profile_id: int) -> ProfileOut:
        profile = self.repository.get_profile(profile_id)
        if profile is None:
            raise ProfileNotFoundError(profile_id)
        return _to_profile_out(profile)

    def matches(self, profile_id: int, limit: int) -> ProfileMatchesResponse:
        if not self.repository.exists(profile_id):
            raise ProfileNotFoundError(profile_id)
        rows = self.repository.find_matches(profile_id, limit)
        return ProfileMatchesResponse(profile_id=profile_id, matches=[_to_match_out(row) for row in rows])


def _to_profile_out(profile: CandidateProfile) -> ProfileOut:
    return ProfileOut(
        id=profile.profile_id,
        name=profile.display_name,
        career_years=profile.experience_years,
        skills=sorted(link.skill.name for link in profile.skills),
        created_at=profile.created_at,
    )


def _to_match_out(row: Mapping) -> MatchOut:
    return MatchOut(
        posting_id=row["posting_id"],
        company_name=row["company_name"],
        title=row["title"],
        location=row["location"],
        career_min_years=row["min_experience_years"],
        career_max_years=row["max_experience_years"],
        score=float(row["score"]),
        score_detail=ScoreDetail(
            required=round(float(row["required_score"]), 1),
            preferred=round(float(row["preferred_score"]), 1),
            career=float(row["career_score"]),
        ),
        required_matched=row["required_matched"],
        required_total=row["required_total"],
        preferred_matched=row["preferred_matched"],
        preferred_total=row["preferred_total"],
        matched_skills=list(row["matched_skills"]),
        missing_required_skills=list(row["missing_required_skills"]),
    )
