from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.repositories.health_repository import HealthRepository
from app.schemas import HealthResponse
from app.services.health_service import HealthService

router = APIRouter(tags=["health"])


def get_health_service(db: Session = Depends(get_db)) -> HealthService:
    return HealthService(HealthRepository(db))


@router.get("/health", response_model=HealthResponse)
def health(response: Response, service: HealthService = Depends(get_health_service)) -> HealthResponse:
    """서버와 DB 연결 상태. DB에 연결할 수 없으면 503을 돌려준다."""
    result = service.check()
    if result.database != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result
