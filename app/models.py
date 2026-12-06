"""docs/ERD.md 설계를 옮긴 SQLAlchemy 2.0 모델."""

import enum
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class PostingStatus(str, enum.Enum):
    NEEDS_REVIEW = "needs_review"
    APPROVED = "approved"


class RequirementType(str, enum.Enum):
    REQUIRED = "required"
    PREFERRED = "preferred"


class IssueType(str, enum.Enum):
    HALLUCINATED_SKILL = "hallucinated_skill"
    CAREER_NOT_IN_SOURCE = "career_not_in_source"
    MISSING_REQUIRED_FIELD = "missing_required_field"
    DUPLICATE_SKILL_TYPE = "duplicate_skill_type"


class Company(Base):
    __tablename__ = "companies"

    company_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    website_url: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    job_postings: Mapped[list["JobPosting"]] = relationship(back_populates="company")


class JobPosting(Base):
    __tablename__ = "job_postings"
    __table_args__ = (
        CheckConstraint("min_experience_years >= 0", name="min_experience_nonnegative"),
        CheckConstraint(
            "max_experience_years IS NULL OR max_experience_years >= min_experience_years",
            name="max_experience_gte_min",
        ),
        CheckConstraint("status IN ('needs_review', 'approved')", name="status_valid"),
        CheckConstraint(
            "summary IS NULL OR array_length(string_to_array(summary, E'\\n'), 1) = 3",
            name="summary_three_lines",
        ),
        Index("ix_job_postings_status", "status"),
        Index("ix_job_postings_company_id", "company_id"),
    )

    posting_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    company_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("companies.company_id", ondelete="RESTRICT")
    )
    title: Mapped[str] = mapped_column(String(300))
    source_url: Mapped[str] = mapped_column(String(1000), unique=True)
    raw_text: Mapped[str] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(200))
    summary: Mapped[str | None] = mapped_column(Text)
    min_experience_years: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    max_experience_years: Mapped[int | None] = mapped_column(SmallInteger)
    status: Mapped[str] = mapped_column(String(20), server_default=PostingStatus.NEEDS_REVIEW.value)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    company: Mapped[Company] = relationship(back_populates="job_postings")
    skills: Mapped[list["JobPostingSkill"]] = relationship(
        back_populates="posting", cascade="all, delete-orphan", passive_deletes=True
    )
    extractions: Mapped[list["LlmExtraction"]] = relationship(
        back_populates="posting", cascade="all, delete-orphan", passive_deletes=True
    )


class Skill(Base):
    __tablename__ = "skills"

    skill_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    category: Mapped[str | None] = mapped_column(String(50))


class JobPostingSkill(Base):
    __tablename__ = "job_posting_skills"
    __table_args__ = (
        CheckConstraint("requirement_type IN ('required', 'preferred')", name="requirement_type_valid"),
        Index("ix_job_posting_skills_skill_id", "skill_id", "requirement_type"),
    )

    posting_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("job_postings.posting_id", ondelete="CASCADE"), primary_key=True
    )
    skill_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("skills.skill_id", ondelete="RESTRICT"), primary_key=True
    )
    requirement_type: Mapped[str] = mapped_column(String(10))

    posting: Mapped[JobPosting] = relationship(back_populates="skills")
    skill: Mapped[Skill] = relationship()


class CandidateProfile(Base):
    __tablename__ = "candidate_profiles"
    __table_args__ = (CheckConstraint("experience_years >= 0", name="experience_nonnegative"),)

    profile_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str | None] = mapped_column(String(255), unique=True)
    experience_years: Mapped[int] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    skills: Mapped[list["ProfileSkill"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan", passive_deletes=True
    )


class ProfileSkill(Base):
    __tablename__ = "profile_skills"
    __table_args__ = (Index("ix_profile_skills_skill_id", "skill_id"),)

    profile_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("candidate_profiles.profile_id", ondelete="CASCADE"), primary_key=True
    )
    skill_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("skills.skill_id", ondelete="RESTRICT"), primary_key=True
    )

    profile: Mapped[CandidateProfile] = relationship(back_populates="skills")
    skill: Mapped[Skill] = relationship()


class LlmExtraction(Base):
    __tablename__ = "llm_extractions"
    __table_args__ = (
        UniqueConstraint("posting_id", "attempt_no", name="uq_llm_extractions_posting_attempt"),
        CheckConstraint("attempt_no >= 1", name="attempt_no_positive"),
        CheckConstraint("input_tokens >= 0", name="input_tokens_nonnegative"),
        CheckConstraint("output_tokens >= 0", name="output_tokens_nonnegative"),
    )

    extraction_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    posting_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("job_postings.posting_id", ondelete="CASCADE")
    )
    attempt_no: Mapped[int] = mapped_column(Integer)
    model_name: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(50))
    raw_response: Mapped[str] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    posting: Mapped[JobPosting] = relationship(back_populates="extractions")
    issues: Mapped[list["ExtractionIssue"]] = relationship(
        back_populates="extraction", cascade="all, delete-orphan", passive_deletes=True
    )


class ExtractionIssue(Base):
    __tablename__ = "extraction_issues"
    __table_args__ = (
        UniqueConstraint(
            "extraction_log_id", "issue_type", "field_name", "detail", name="uq_extraction_issues"
        ),
        Index("ix_extraction_issues_extraction_log_id", "extraction_log_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    extraction_log_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("llm_extractions.extraction_id", ondelete="CASCADE")
    )
    issue_type: Mapped[IssueType] = mapped_column(
        Enum(
            IssueType,
            name="extraction_issue_type",
            values_callable=lambda enum_cls: [member.value for member in enum_cls],
        )
    )
    field_name: Mapped[str] = mapped_column(String(100))
    detail: Mapped[str] = mapped_column(String(500))

    extraction: Mapped[LlmExtraction] = relationship(back_populates="issues")
