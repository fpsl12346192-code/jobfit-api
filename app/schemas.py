from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    database: Literal["ok", "unavailable"]


# ---------- LLM 응답 형식 ----------
# 여기서는 "형식"만 본다. 형식이 틀리면 LLM을 1번 다시 부른다.
# 내용 검증(환각, 경력 근거, 필수 항목, 중복)은 services/extraction_validation.py가 한다.

SkillName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
CareerYears = Annotated[int, Field(ge=0, le=50)]


class ExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # 빈 문자열은 형식 오류가 아니라 검증 3번(필수 항목)에서 잡는다.
    company_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
    location: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None
    career_min_years: CareerYears
    career_max_years: CareerYears | None
    required_skills: list[SkillName]
    preferred_skills: list[SkillName]
    summary: list[str] = Field(min_length=3, max_length=3)

    @field_validator("location")
    @classmethod
    def _blank_location_is_none(cls, value: str | None) -> str | None:
        return value or None

    @field_validator("summary")
    @classmethod
    def _one_line_each(cls, lines: list[str]) -> list[str]:
        cleaned = [" ".join(line.split()) for line in lines]
        if any(not line for line in cleaned):
            raise ValueError("요약 문장이 비어 있습니다")
        return cleaned

    @model_validator(mode="after")
    def _career_range(self) -> "ExtractionResult":
        if self.career_max_years is not None and self.career_max_years < self.career_min_years:
            raise ValueError("career_max_years는 career_min_years보다 작을 수 없습니다")
        return self


# ---------- API 요청 / 응답 ----------


class ExtractRequest(BaseModel):
    text: str = Field(min_length=1, max_length=50_000, description="채용공고 원문")

    @field_validator("text")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("공고 원문이 비어 있습니다")
        return value


class IssueOut(BaseModel):
    issue_type: str
    field_name: str
    detail: str


class ExtractionOut(BaseModel):
    extraction_id: int
    attempt_no: int
    model_name: str
    prompt_version: str
    input_tokens: int
    output_tokens: int
    raw_response: str
    created_at: datetime
    issues: list[IssueOut]


class PostingListItem(BaseModel):
    id: int
    company_name: str
    title: str
    location: str | None
    career_min_years: int
    career_max_years: int | None
    status: str
    created_at: datetime


class ProfileCreate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    career_years: CareerYears
    skills: list[SkillName] = Field(default_factory=list, max_length=50)


class ProfileOut(BaseModel):
    id: int
    name: str
    career_years: int
    skills: list[str]
    created_at: datetime


class ScoreDetail(BaseModel):
    required: float = Field(description="필수 기술 일치 비율 × 70")
    preferred: float = Field(description="우대 기술 일치 비율 × 20")
    career: float = Field(description="경력이 공고 범위 안이면 10")


class MatchOut(BaseModel):
    posting_id: int
    company_name: str
    title: str
    location: str | None
    career_min_years: int
    career_max_years: int | None
    score: float
    score_detail: ScoreDetail
    required_matched: int
    required_total: int
    preferred_matched: int
    preferred_total: int
    matched_skills: list[str]
    missing_required_skills: list[str]


class ProfileMatchesResponse(BaseModel):
    profile_id: int
    matches: list[MatchOut]


class SkillStat(BaseModel):
    skill: str
    posting_count: int = Field(description="이 기술을 요구하는 approved 공고 수(필수+우대)")
    required_count: int
    preferred_count: int


class PostingDetail(PostingListItem):
    updated_at: datetime
    required_skills: list[str]
    preferred_skills: list[str]
    summary: list[str]
    raw_text: str
    latest_extraction: ExtractionOut | None
