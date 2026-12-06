from fastapi import FastAPI

from app.routers import health, postings, profiles, stats

app = FastAPI(title="jobfit-api")
app.include_router(health.router)
app.include_router(postings.router)
app.include_router(profiles.router)
app.include_router(stats.router)
