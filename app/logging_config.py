"""로그 설정과 요청 로그 미들웨어.

로그에 남기지 않는 것: API 키, 요청·응답 본문(공고 원문 포함), 쿼리 문자열.
"""

import logging
import time

from fastapi import FastAPI, Request

request_logger = logging.getLogger("app.request")


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    # httpx/anthropic SDK의 DEBUG 로그에는 요청 헤더가 찍힐 수 있으므로 WARNING 이상만 남긴다.
    for noisy in ("httpx", "httpcore", "anthropic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def add_request_logging(app: FastAPI) -> None:
    @app.middleware("http")
    async def log_request(request: Request, call_next):
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            elapsed_ms = (time.perf_counter() - started) * 1000
            # 경로만 남긴다. 쿼리 문자열과 본문은 남기지 않는다.
            request_logger.info(
                "%s %s %d %.1fms", request.method, request.url.path, status_code, elapsed_ms
            )
