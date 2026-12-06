from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.llm import get_llm_client
from app.llm.base import LLMClient
from app.models import PostingStatus
from app.repositories.posting_repository import PostingRepository
from app.schemas import ExtractRequest, PostingDetail, PostingListItem
from app.services.posting_service import PostingService

# 오류(404 없는 공고, 409 중복, 502/504 LLM 실패, 422 입력 오류)는 app/errors.py의 핸들러가 응답으로 바꾼다.
router = APIRouter(prefix="/postings", tags=["postings"])


def get_posting_service(
    db: Session = Depends(get_db),
    llm: LLMClient = Depends(get_llm_client),
) -> PostingService:
    return PostingService(PostingRepository(db), llm)


@router.post("/extract", response_model=PostingDetail, status_code=status.HTTP_201_CREATED)
def extract_posting(body: ExtractRequest, service: PostingService = Depends(get_posting_service)) -> PostingDetail:
    """공고 원문에서 LLM으로 정보를 추출해 저장한다. 검증에 걸리면 needs_review로 저장된다."""
    return service.extract(body.text)


@router.get("", response_model=list[PostingListItem])
def list_postings(
    status_filter: PostingStatus | None = Query(None, alias="status"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    service: PostingService = Depends(get_posting_service),
) -> list[PostingListItem]:
    return service.list_postings(status_filter, limit, offset)


@router.get("/{posting_id}", response_model=PostingDetail)
def get_posting(posting_id: int, service: PostingService = Depends(get_posting_service)) -> PostingDetail:
    return service.get(posting_id)


@router.patch("/{posting_id}/approve", response_model=PostingDetail)
def approve_posting(posting_id: int, service: PostingService = Depends(get_posting_service)) -> PostingDetail:
    return service.approve(posting_id)
