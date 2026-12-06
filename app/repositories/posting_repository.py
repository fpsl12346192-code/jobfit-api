from collections.abc import Iterable, Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models import Company, JobPosting, JobPostingSkill, LlmExtraction, Skill
from app.repositories.skill_repository import get_or_create_skills


class SourceUrlTakenError(Exception):
    """같은 원문(source_url)의 공고가 이미 저장돼 있다."""

    def __init__(self, posting_id: int) -> None:
        super().__init__(f"source_url already used by posting {posting_id}")
        self.posting_id = posting_id


class PostingRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def find_id_by_source_url(self, source_url: str) -> int | None:
        return self.db.scalar(select(JobPosting.posting_id).where(JobPosting.source_url == source_url))

    def get_or_create_company(self, name: str) -> Company:
        company = self.db.scalar(select(Company).where(Company.name == name))
        if company is None:
            company = Company(name=name)
            self.db.add(company)
            self.db.flush()
        return company

    def get_or_create_skills(self, names: Iterable[str]) -> dict[str, Skill]:
        return get_or_create_skills(self.db, names)

    def save_new_posting(self, posting: JobPosting) -> int:
        """공고와 그에 딸린 기술 연결, 추출 기록, 검증 문제를 함께 저장하고 커밋한다.

        같은 source_url의 공고가 먼저 저장됐으면 롤백하고 SourceUrlTakenError를 던진다.
        """
        source_url = posting.source_url
        try:
            self.db.add(posting)
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            existing_id = self.find_id_by_source_url(source_url)
            if existing_id is None:
                raise
            raise SourceUrlTakenError(existing_id) from None
        return posting.posting_id

    def list_postings(self, status: str | None, limit: int, offset: int) -> Sequence[JobPosting]:
        query = select(JobPosting).options(selectinload(JobPosting.company))
        if status is not None:
            query = query.where(JobPosting.status == status)
        query = query.order_by(JobPosting.posting_id.desc()).limit(limit).offset(offset)
        return self.db.scalars(query).all()

    def get_posting(self, posting_id: int) -> JobPosting | None:
        query = (
            select(JobPosting)
            .where(JobPosting.posting_id == posting_id)
            .options(
                selectinload(JobPosting.company),
                selectinload(JobPosting.skills).selectinload(JobPostingSkill.skill),
                selectinload(JobPosting.extractions).selectinload(LlmExtraction.issues),
            )
            .execution_options(populate_existing=True)
        )
        return self.db.scalar(query)

    def commit(self) -> None:
        self.db.commit()
