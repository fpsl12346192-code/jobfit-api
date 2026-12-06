"""review fixes: 열 이름 정리, summary NOT NULL, 쓰지 않는 열 삭제

- job_postings.source_url → source_hash (원문 SHA-256 해시가 들어가므로)
- job_postings.summary NOT NULL, 3줄 CHECK에서 "IS NULL OR" 제거
- companies.website_url, candidate_profiles.email, skills.category 삭제
- extraction_issues.extraction_log_id → extraction_id (FK·인덱스 이름도 함께)
- CHECK 제약 이름 바로잡기: 0001에서 이름 규칙이 두 번 적용돼
  "ck_job_postings_ck_job_postings_status_valid"처럼 만들어졌다(63자를 넘은 두 개는 잘리고 해시가 붙음).
  모델·ERD의 이름("ck_job_postings_status_valid")으로 바꾼다.

제약 작업은 SQL을 직접 실행한다. op.create_check_constraint 등은 app/db.py의 이름 규칙을 한 번 더 붙일 수 있다.

Revision ID: 0002_review_fixes
Revises: 0001_initial
Create Date: 2026-12-06
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_review_fixes"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (표, 0001이 실제로 만든 이름, 바로잡은 이름). summary 제약은 내용도 바뀌므로 따로 처리한다.
CHECK_RENAMES = [
    ("candidate_profiles", "ck_candidate_profiles_ck_candidate_profiles_experience__9b61",
     "ck_candidate_profiles_experience_nonnegative"),
    ("job_posting_skills", "ck_job_posting_skills_ck_job_posting_skills_requirement_f61b",
     "ck_job_posting_skills_requirement_type_valid"),
    ("job_postings", "ck_job_postings_ck_job_postings_max_experience_gte_min",
     "ck_job_postings_max_experience_gte_min"),
    ("job_postings", "ck_job_postings_ck_job_postings_min_experience_nonnegative",
     "ck_job_postings_min_experience_nonnegative"),
    ("job_postings", "ck_job_postings_ck_job_postings_status_valid",
     "ck_job_postings_status_valid"),
    ("llm_extractions", "ck_llm_extractions_ck_llm_extractions_attempt_no_positive",
     "ck_llm_extractions_attempt_no_positive"),
    ("llm_extractions", "ck_llm_extractions_ck_llm_extractions_input_tokens_nonnegative",
     "ck_llm_extractions_input_tokens_nonnegative"),
    ("llm_extractions", "ck_llm_extractions_ck_llm_extractions_output_tokens_nonnegative",
     "ck_llm_extractions_output_tokens_nonnegative"),
]
OLD_SUMMARY_CHECK = "ck_job_postings_ck_job_postings_summary_three_lines"
SUMMARY_CHECK = "ck_job_postings_summary_three_lines"
THREE_LINES = "array_length(string_to_array(summary, E'\\n'), 1) = 3"


def _rename(table: str, old: str, new: str) -> None:
    op.execute(f"ALTER TABLE {table} RENAME CONSTRAINT {old} TO {new}")


def upgrade() -> None:
    # 0. CHECK 제약 이름 바로잡기
    for table, old, new in CHECK_RENAMES:
        _rename(table, old, new)

    # 1. source_url → source_hash
    op.alter_column("job_postings", "source_url", new_column_name="source_hash")
    _rename("job_postings", "uq_job_postings_source_url", "uq_job_postings_source_hash")

    # 2. summary NOT NULL. 서비스는 항상 3줄을 넣으므로 NULL 행은 없어야 한다.
    #    있으면 임의 값으로 채우지 않고 멈춘다(어떤 요약을 넣을지는 사람이 정해야 한다).
    null_count = op.get_bind().scalar(sa.text("SELECT count(*) FROM job_postings WHERE summary IS NULL"))
    if null_count:
        raise RuntimeError(
            f"job_postings.summary가 NULL인 행이 {null_count}개 있습니다. 요약을 채운 뒤 다시 실행하세요."
        )
    op.execute(f"ALTER TABLE job_postings DROP CONSTRAINT {OLD_SUMMARY_CHECK}")
    op.execute(f"ALTER TABLE job_postings ADD CONSTRAINT {SUMMARY_CHECK} CHECK ({THREE_LINES})")
    op.alter_column("job_postings", "summary", existing_type=sa.Text(), nullable=False)

    # 3. 쓰지 않는 열 삭제 (email의 UNIQUE 제약은 열과 함께 지워진다)
    op.drop_column("companies", "website_url")
    op.drop_column("candidate_profiles", "email")
    op.drop_column("skills", "category")

    # 4. extraction_log_id → extraction_id
    op.alter_column("extraction_issues", "extraction_log_id", new_column_name="extraction_id")
    _rename(
        "extraction_issues",
        "fk_extraction_issues_extraction_log_id_llm_extractions",
        "fk_extraction_issues_extraction_id_llm_extractions",
    )
    op.execute("ALTER INDEX ix_extraction_issues_extraction_log_id RENAME TO ix_extraction_issues_extraction_id")


def downgrade() -> None:
    # 삭제한 열은 빈 값(NULL)으로 되살아난다. 지운 데이터는 복구되지 않는다.
    op.execute("ALTER INDEX ix_extraction_issues_extraction_id RENAME TO ix_extraction_issues_extraction_log_id")
    _rename(
        "extraction_issues",
        "fk_extraction_issues_extraction_id_llm_extractions",
        "fk_extraction_issues_extraction_log_id_llm_extractions",
    )
    op.alter_column("extraction_issues", "extraction_id", new_column_name="extraction_log_id")

    op.add_column("skills", sa.Column("category", sa.String(50), nullable=True))
    op.add_column("candidate_profiles", sa.Column("email", sa.String(255), nullable=True))
    op.execute("ALTER TABLE candidate_profiles ADD CONSTRAINT uq_candidate_profiles_email UNIQUE (email)")
    op.add_column("companies", sa.Column("website_url", sa.String(500), nullable=True))

    op.alter_column("job_postings", "summary", existing_type=sa.Text(), nullable=True)
    op.execute(f"ALTER TABLE job_postings DROP CONSTRAINT {SUMMARY_CHECK}")
    op.execute(
        f"ALTER TABLE job_postings ADD CONSTRAINT {OLD_SUMMARY_CHECK} CHECK (summary IS NULL OR {THREE_LINES})"
    )

    _rename("job_postings", "uq_job_postings_source_hash", "uq_job_postings_source_url")
    op.alter_column("job_postings", "source_hash", new_column_name="source_url")

    for table, old, new in CHECK_RENAMES:
        _rename(table, new, old)
