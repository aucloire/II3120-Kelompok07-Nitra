import logging
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.router import api_router
from app.core.config import app_env, cors_origins, validate_security_config
from app.db import get_engine

logger = logging.getLogger("nitra.audit")


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_security_config()
    yield


app = FastAPI(
    title="Nitrá API",
    description="D3 development API. Business paths follow D2 BAB 3.3.",
    version="0.3.0",
    lifespan=lifespan,
    docs_url="/docs" if app_env() == "development" else None,
    openapi_url="/openapi.json" if app_env() == "development" else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=[
        "Content-Type", "Authorization", "X-Device-Key", "X-Operator-Key",
        "X-Manager-Key", "Idempotency-Key",
    ],
    expose_headers=["X-Request-ID", "Retry-After"],
)
app.include_router(api_router)


@app.middleware("http")
async def request_audit(request: Request, call_next):
    request_id = uuid4().hex
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/v1/auth"):
        response.headers["Cache-Control"] = "no-store"
    if request.method in {"POST", "PATCH", "DELETE"} or response.status_code in {401, 403}:
        logger.info(
            "request_id=%s actor=%s role=%s method=%s path=%s status=%d",
            request_id,
            getattr(request.state, "actor_label", "anonymous"),
            getattr(request.state, "actor_role", "unverified"),
            request.method,
            request.url.path,
            response.status_code,
        )
    return response


@app.get("/health", tags=["technical"])
def health() -> dict[str, str]:
    return {"status": "ok", "environment": app_env()}


@app.get("/ready", tags=["technical"])
def ready() -> dict[str, str]:
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="database unavailable") from exc
    return {"status": "ready", "database": "connected"}
