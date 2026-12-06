from fastapi import FastAPI

from app.errors import register_error_handlers
from app.logging_config import add_request_logging, configure_logging
from app.routers import health, postings, profiles, stats

configure_logging()

app = FastAPI(title="jobfit-api")
register_error_handlers(app)
add_request_logging(app)

app.include_router(health.router)
app.include_router(postings.router)
app.include_router(profiles.router)
app.include_router(stats.router)
