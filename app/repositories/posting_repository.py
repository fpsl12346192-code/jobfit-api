from collections.abc import Iterable, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Company, JobPosting, JobPostingSkill, LlmExtraction, Skill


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
        """이름(이미 정규화된 소문자)으로 기술을 찾고, 없는 것만 새로 만든다."""
        unique_names = list(dict.fromkeys(names))
        if not unique_names:
            return {}
        skills = {
            skill.name: skill for skill in self.db.scalars(select(Skill).where(Skill.name.in_(unique_names)))
        }
        for name in unique_names:
            if name not in skills:
                skill = Skill(name=name)
                self.db.add(skill)
                skills[name] = skill
        self.db.flush()
        return skills

    def add_posting(self, posting: JobPosting) -> JobPosting:
        """공고와 그에 딸린 기술 연결, 추출 기록, 검증 문제를 함께 저장한다(커밋은 하지 않음)."""
        self.db.add(posting)
        self.db.flush()
        return posting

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

    def rollback(self) -> None:
        self.db.rollback()
