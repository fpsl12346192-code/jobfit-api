from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.repositories.profile_repository import ProfileRepository
from app.schemas import ProfileCreate, ProfileMatchesResponse, ProfileOut
from app.services.profile_service import ProfileNotFoundError, ProfileService

router = APIRouter(prefix="/profiles", tags=["profiles"])


def get_profile_service(db: Session = Depends(get_db)) -> ProfileService:
    return ProfileService(ProfileRepository(db))


@router.post("", response_model=ProfileOut, status_code=status.HTTP_201_CREATED)
def create_profile(body: ProfileCreate, service: ProfileService = Depends(get_profile_service)) -> ProfileOut:
    return service.create(body)


@router.get("/{profile_id}", response_model=ProfileOut)
def get_profile(profile_id: int, service: ProfileService = Depends(get_profile_service)) -> ProfileOut:
    try:
        return service.get(profile_id)
    except ProfileNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/{profile_id}/matches", response_model=ProfileMatchesResponse)
def get_matches(
    profile_id: int,
    limit: int = Query(10, ge=1, le=50),
    service: ProfileService = Depends(get_profile_service),
) -> ProfileMatchesResponse:
    """approved 공고와의 매칭 점수(100점 만점)를 높은 순으로 돌려준다."""
    try:
        return service.matches(profile_id, limit)
    except ProfileNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
