from fastapi import FastAPI

from app.routers import health

app = FastAPI(title="jobfit-api")
app.include_router(health.router)
