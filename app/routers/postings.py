from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.llm import get_llm_client
from app.llm.base import LLMClient
from app.models import PostingStatus
from app.repositories.posting_repository import PostingRepository
from app.schemas import ExtractRequest, PostingDetail, PostingListItem
from app.services.posting_service import (
    DuplicatePostingError,
    ExtractionFailedError,
    PostingNotFoundError,
    PostingService,
)

router = APIRouter(prefix="/postings", tags=["postings"])


def get_posting_service(
    db: Session = Depends(get_db),
    llm: LLMClient = Depends(get_llm_client),
) -> PostingService:
    return PostingService(PostingRepository(db), llm)


@router.post("/extract", response_model=PostingDetail, status_code=status.HTTP_201_CREATED)
def extract_posting(body: ExtractRequest, service: PostingService = Depends(get_posting_service)) -> PostingDetail:
    """공고 원문에서 LLM으로 정보를 추출해 저장한다. 검증에 걸리면 needs_review로 저장된다."""
    try:
        return service.extract(body.text)
    except DuplicatePostingError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail={"message": str(exc), "posting_id": exc.posting_id}
        ) from exc
    except ExtractionFailedError as exc:
        code = status.HTTP_504_GATEWAY_TIMEOUT if exc.timed_out else status.HTTP_502_BAD_GATEWAY
        raise HTTPException(code, detail=str(exc)) from exc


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
    try:
        return service.get(posting_id)
    except PostingNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.patch("/{posting_id}/approve", response_model=PostingDetail)
def approve_posting(posting_id: int, service: PostingService = Depends(get_posting_service)) -> PostingDetail:
    try:
        return service.approve(posting_id)
    except PostingNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
