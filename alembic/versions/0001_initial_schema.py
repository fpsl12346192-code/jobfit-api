"""initial schema: docs/ERD.md의 표 8개

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-06
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 제약/인덱스 이름은 app/db.py의 NAMING_CONVENTION으로 모델이 만드는 이름과 같게 적었다.

extraction_issue_type = sa.Enum(
    "hallucinated_skill",
    "career_not_in_source",
    "missing_required_field",
    "duplicate_skill_type",
    name="extraction_issue_type",
)


def upgrade() -> None:
    op.create_table(
        "companies",
        sa.Column("company_id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("website_url", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("company_id", name="pk_companies"),
        sa.UniqueConstraint("name", name="uq_companies_name"),
    )

    op.create_table(
        "skills",
        sa.Column("skill_id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("category", sa.String(50), nullable=True),
        sa.PrimaryKeyConstraint("skill_id", name="pk_skills"),
        sa.UniqueConstraint("name", name="uq_skills_name"),
    )

    op.create_table(
        "candidate_profiles",
        sa.Column("profile_id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("experience_years", sa.SmallInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("profile_id", name="pk_candidate_profiles"),
        sa.UniqueConstraint("email", name="uq_candidate_profiles_email"),
        sa.CheckConstraint("experience_years >= 0", name="ck_candidate_profiles_experience_nonnegative"),
    )

    op.create_table(
        "job_postings",
        sa.Column("posting_id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("company_id", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("source_url", sa.String(1000), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("location", sa.String(200), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("min_experience_years", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("max_experience_years", sa.SmallInteger(), nullable=True),
        sa.Column("status", sa.String(20), server_default="needs_review", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("posting_id", name="pk_job_postings"),
        sa.ForeignKeyConstraint(
            ["company_id"],
            ["companies.company_id"],
            name="fk_job_postings_company_id_companies",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("source_url", name="uq_job_postings_source_url"),
        sa.CheckConstraint("min_experience_years >= 0", name="ck_job_postings_min_experience_nonnegative"),
        sa.CheckConstraint(
            "max_experience_years IS NULL OR max_experience_years >= min_experience_years",
            name="ck_job_postings_max_experience_gte_min",
        ),
        sa.CheckConstraint("status IN ('needs_review', 'approved')", name="ck_job_postings_status_valid"),
        sa.CheckConstraint(
            "summary IS NULL OR array_length(string_to_array(summary, E'\\n'), 1) = 3",
            name="ck_job_postings_summary_three_lines",
        ),
    )
    op.create_index("ix_job_postings_status", "job_postings", ["status"])
    op.create_index("ix_job_postings_company_id", "job_postings", ["company_id"])

    op.create_table(
        "job_posting_skills",
        sa.Column("posting_id", sa.BigInteger(), nullable=False),
        sa.Column("skill_id", sa.BigInteger(), nullable=False),
        sa.Column("requirement_type", sa.String(10), nullable=False),
        sa.PrimaryKeyConstraint("posting_id", "skill_id", name="pk_job_posting_skills"),
        sa.ForeignKeyConstraint(
            ["posting_id"],
            ["job_postings.posting_id"],
            name="fk_job_posting_skills_posting_id_job_postings",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["skills.skill_id"],
            name="fk_job_posting_skills_skill_id_skills",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "requirement_type IN ('required', 'preferred')",
            name="ck_job_posting_skills_requirement_type_valid",
        ),
    )
    op.create_index(
        "ix_job_posting_skills_skill_id", "job_posting_skills", ["skill_id", "requirement_type"]
    )

    op.create_table(
        "profile_skills",
        sa.Column("profile_id", sa.BigInteger(), nullable=False),
        sa.Column("skill_id", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("profile_id", "skill_id", name="pk_profile_skills"),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["candidate_profiles.profile_id"],
            name="fk_profile_skills_profile_id_candidate_profiles",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["skills.skill_id"],
            name="fk_profile_skills_skill_id_skills",
            ondelete="RESTRICT",
        ),
    )
    op.create_index("ix_profile_skills_skill_id", "profile_skills", ["skill_id"])

    op.create_table(
        "llm_extractions",
        sa.Column("extraction_id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("posting_id", sa.BigInteger(), nullable=False),
        sa.Column("attempt_no", sa.Integer(), nullable=False),
        sa.Column("model_name", sa.String(100), nullable=False),
        sa.Column("prompt_version", sa.String(50), nullable=False),
        sa.Column("raw_response", sa.Text(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("extraction_id", name="pk_llm_extractions"),
        sa.ForeignKeyConstraint(
            ["posting_id"],
            ["job_postings.posting_id"],
            name="fk_llm_extractions_posting_id_job_postings",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("posting_id", "attempt_no", name="uq_llm_extractions_posting_attempt"),
        sa.CheckConstraint("attempt_no >= 1", name="ck_llm_extractions_attempt_no_positive"),
        sa.CheckConstraint("input_tokens >= 0", name="ck_llm_extractions_input_tokens_nonnegative"),
        sa.CheckConstraint("output_tokens >= 0", name="ck_llm_extractions_output_tokens_nonnegative"),
    )

    # ENUM 타입 extraction_issue_type은 이 create_table이 실행될 때 함께 만들어진다.
    op.create_table(
        "extraction_issues",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("extraction_log_id", sa.BigInteger(), nullable=False),
        sa.Column("issue_type", extraction_issue_type, nullable=False),
        sa.Column("field_name", sa.String(100), nullable=False),
        sa.Column("detail", sa.String(500), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_extraction_issues"),
        sa.ForeignKeyConstraint(
            ["extraction_log_id"],
            ["llm_extractions.extraction_id"],
            name="fk_extraction_issues_extraction_log_id_llm_extractions",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "extraction_log_id", "issue_type", "field_name", "detail", name="uq_extraction_issues"
        ),
    )
    op.create_index(
        "ix_extraction_issues_extraction_log_id", "extraction_issues", ["extraction_log_id"]
    )


def downgrade() -> None:
    op.drop_table("extraction_issues")
    extraction_issue_type.drop(op.get_bind(), checkfirst=True)
    op.drop_table("llm_extractions")
    op.drop_table("profile_skills")
    op.drop_table("job_posting_skills")
    op.drop_table("job_postings")
    op.drop_table("candidate_profiles")
    op.drop_table("skills")
    op.drop_table("companies")
