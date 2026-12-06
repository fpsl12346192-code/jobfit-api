"""모든 오류 응답을 {"error": {"code": ..., "message": ...}} 형식으로 맞춘다.

Service는 AppError의 하위 예외를 던지고, Router는 잡지 않는다. 여기 등록한 핸들러가 HTTP 응답으로 바꾼다.
"""

import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


class AppError(Exception):
    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    code: str = "internal_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"


class ConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "conflict"


class LLMFailedError(AppError):
    status_code = status.HTTP_502_BAD_GATEWAY
    code = "llm_failed"


class LLMTimeoutAppError(AppError):
    status_code = status.HTTP_504_GATEWAY_TIMEOUT
    code = "llm_timeout"


def error_body(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message}}


_HTTP_CODES = {
    status.HTTP_404_NOT_FOUND: "not_found",
    status.HTTP_405_METHOD_NOT_ALLOWED: "method_not_allowed",
}


def _validation_message(exc: RequestValidationError) -> str:
    parts = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error.get("loc", ()) if part != "body")
        parts.append(f"{location}: {error.get('msg')}" if location else str(error.get("msg")))
    return "; ".join(parts) or "입력 값이 올바르지 않습니다"


async def _handle_app_error(request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=error_body(exc.code, exc.message))


async def _handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # 입력 값 자체(공고 원문일 수 있음)는 응답·로그에 넣지 않고, 어느 필드가 왜 틀렸는지만 알려 준다.
    return JSONResponse(
        status_code=422,  # Starlette 버전에 따라 상수 이름이 달라(ENTITY/CONTENT) 숫자로 쓴다
        content=error_body("validation_error", _validation_message(exc)),
    )


async def _handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    # 없는 경로(404), 허용되지 않는 메서드(405) 등 FastAPI가 직접 내는 오류도 같은 형식으로 맞춘다.
    code = _HTTP_CODES.get(exc.status_code, "http_error")
    message = exc.detail if isinstance(exc.detail, str) else "요청을 처리할 수 없습니다"
    return JSONResponse(status_code=exc.status_code, content=error_body(code, message), headers=exc.headers)


async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("처리하지 못한 예외: %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=error_body("internal_error", "서버 내부 오류가 발생했습니다"),
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _handle_app_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
    app.add_exception_handler(Exception, _handle_unexpected)
