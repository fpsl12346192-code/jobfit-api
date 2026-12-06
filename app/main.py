from fastapi import FastAPI

from app.routers import health, postings

app = FastAPI(title="jobfit-api")
app.include_router(health.router)
app.include_router(postings.router)
