from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.router import api_router
from app.core.config import app_env
from app.db import get_engine

app = FastAPI(
    title="Nitrá API",
    description="D3 development skeleton. Business endpoints follow D2 BAB 3.3.",
    version="0.1.0",
)

# Restrict development browser origins; do not use wildcard CORS with credentials.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5174", "http://127.0.0.1:5174"],
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=[
        "Content-Type", "Authorization", "X-Device-Key", "X-Operator-Key", "X-Manager-Key"
    ],
)
app.include_router(api_router)


@app.get("/health", tags=["technical"])
def health() -> dict[str, str]:
    """Process liveness only; this does not verify database or business functions."""
    return {"status": "ok", "environment": app_env()}


@app.get("/ready", tags=["technical"])
def ready() -> dict[str, str]:
    """Check that the PostgreSQL connection works."""
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc
    return {"status": "ready", "database": "connected"}
