import hashlib

from sqlalchemy.exc import IntegrityError

from app.llm.base import LLMClient, LLMError, LLMTimeoutError
from app.models import (
    ExtractionIssue,
    JobPosting,
    JobPostingSkill,
    LlmExtraction,
    PostingStatus,
    RequirementType,
)
from app.repositories.posting_repository import PostingRepository
from app.schemas import ExtractionOut, IssueOut, PostingDetail, PostingListItem
from app.services.extraction_validation import validate_extraction
from app.skill_catalog import normalize_skill

# 회사명·직무명을 추출하지 못했을 때 NOT NULL 열에 넣는 자리표시값. 이 경우 공고는 needs_review가 된다.
UNKNOWN_COMPANY = "(회사명 미확인)"
UNKNOWN_TITLE = "(직무명 미확인)"


class PostingNotFoundError(Exception):
    def __init__(self, posting_id: int) -> None:
        super().__init__(f"공고 {posting_id}번이 없습니다")
        self.posting_id = posting_id


class DuplicatePostingError(Exception):
    def __init__(self, posting_id: int) -> None:
        super().__init__(f"같은 원문의 공고가 이미 있습니다 (id={posting_id})")
        self.posting_id = posting_id


class ExtractionFailedError(Exception):
    def __init__(self, message: str, timed_out: bool = False) -> None:
        super().__init__(message)
        self.timed_out = timed_out


def source_key(text: str) -> str:
    """공고 원문을 구분하는 키. 요청에 URL이 없으므로 원문 해시를 job_postings.source_url에 넣는다."""
    normalized = "\n".join(line.rstrip() for line in text.strip().splitlines())
    return "sha256:" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


class PostingService:
    def __init__(self, repository: PostingRepository, llm: LLMClient) -> None:
        self.repository = repository
        self.llm = llm

    def extract(self, text: str) -> PostingDetail:
        key = source_key(text)
        existing_id = self.repository.find_id_by_source_url(key)
        if existing_id is not None:
            raise DuplicatePostingError(existing_id)

        try:
            outcome = self.llm.extract(text)
        except LLMError as exc:
            raise ExtractionFailedError(str(exc), timed_out=isinstance(exc, LLMTimeoutError)) from exc

        result = outcome.result
        issues = validate_extraction(text, result)
        status = PostingStatus.NEEDS_REVIEW if issues else PostingStatus.APPROVED

        # 기술 이름은 소문자 표준 이름으로 저장한다. 필수와 우대에 모두 있으면 필수로 저장한다(검증 4번에 기록됨).
        required = _unique([normalize_skill(name) for name in result.required_skills])
        preferred = [
            name
            for name in _unique([normalize_skill(n) for n in result.preferred_skills])
            if name not in required
        ]
        skills = self.repository.get_or_create_skills(required + preferred)

        posting = JobPosting(
            company=self.repository.get_or_create_company(result.company_name or UNKNOWN_COMPANY),
            title=result.title or UNKNOWN_TITLE,
            source_url=key,
            raw_text=text,
            location=result.location,
            summary="\n".join(result.summary),
            min_experience_years=result.career_min_years,
            max_experience_years=result.career_max_years,
            status=status.value,
            skills=[
                *(JobPostingSkill(skill=skills[n], requirement_type=RequirementType.REQUIRED.value) for n in required),
                *(JobPostingSkill(skill=skills[n], requirement_type=RequirementType.PREFERRED.value) for n in preferred),
            ],
            extractions=[
                LlmExtraction(
                    attempt_no=1,
                    model_name=outcome.model_name,
                    prompt_version=outcome.prompt_version,
                    raw_response=outcome.raw_response,
                    input_tokens=outcome.input_tokens,
                    output_tokens=outcome.output_tokens,
                    issues=[
                        ExtractionIssue(issue_type=i.issue_type, field_name=i.field_name, detail=i.detail)
                        for i in issues
                    ],
                )
            ],
        )

        try:
            self.repository.add_posting(posting)
            self.repository.commit()
        except IntegrityError:
            # 같은 원문이 동시에 두 번 들어온 경우
            self.repository.rollback()
            existing_id = self.repository.find_id_by_source_url(key)
            if existing_id is not None:
                raise DuplicatePostingError(existing_id) from None
            raise

        return self.get(posting.posting_id)

    def list_postings(self, status: PostingStatus | None, limit: int, offset: int) -> list[PostingListItem]:
        postings = self.repository.list_postings(status.value if status else None, limit, offset)
        return [_to_list_item(p) for p in postings]

    def get(self, posting_id: int) -> PostingDetail:
        posting = self.repository.get_posting(posting_id)
        if posting is None:
            raise PostingNotFoundError(posting_id)
        return _to_detail(posting)

    def approve(self, posting_id: int) -> PostingDetail:
        posting = self.repository.get_posting(posting_id)
        if posting is None:
            raise PostingNotFoundError(posting_id)
        if posting.status != PostingStatus.APPROVED.value:
            posting.status = PostingStatus.APPROVED.value
            self.repository.commit()
        return self.get(posting_id)


def _to_list_item(posting: JobPosting) -> PostingListItem:
    return PostingListItem(
        id=posting.posting_id,
        company_name=posting.company.name,
        title=posting.title,
        location=posting.location,
        career_min_years=posting.min_experience_years,
        career_max_years=posting.max_experience_years,
        status=posting.status,
        created_at=posting.created_at,
    )


def _to_detail(posting: JobPosting) -> PostingDetail:
    def skills_of(kind: RequirementType) -> list[str]:
        return sorted(link.skill.name for link in posting.skills if link.requirement_type == kind.value)

    latest = max(posting.extractions, key=lambda e: e.attempt_no, default=None)
    latest_out = None
    if latest is not None:
        latest_out = ExtractionOut(
            extraction_id=latest.extraction_id,
            attempt_no=latest.attempt_no,
            model_name=latest.model_name,
            prompt_version=latest.prompt_version,
            input_tokens=latest.input_tokens,
            output_tokens=latest.output_tokens,
            raw_response=latest.raw_response,
            created_at=latest.created_at,
            issues=[
                IssueOut(issue_type=i.issue_type.value, field_name=i.field_name, detail=i.detail)
                for i in sorted(latest.issues, key=lambda i: i.id)
            ],
        )

    base = _to_list_item(posting)
    return PostingDetail(
        **base.model_dump(),
        updated_at=posting.updated_at,
        required_skills=skills_of(RequirementType.REQUIRED),
        preferred_skills=skills_of(RequirementType.PREFERRED),
        summary=posting.summary.split("\n") if posting.summary else [],
        raw_text=posting.raw_text,
        latest_extraction=latest_out,
    )
