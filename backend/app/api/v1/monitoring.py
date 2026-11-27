"""Monitoring API routes."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.config import hosted_enabled, hybrid_do_enabled
from app.core.hybrid import DEMO_POND_ID, POND_ID
from app.core.ingest_auth import authorize_ingest, authorize_monitoring_read
from app.schemas.monitoring import (
    LatestReadingResponse,
    ParameterCode,
    PondList,
    ReadingAccepted,
    ReadingCreate,
    ReadingHistoryResponse,
)
from app.services.monitoring import (
    get_latest_readings,
    get_reading_history,
    list_ponds,
    save_reading,
)

router = APIRouter(tags=["Water Quality Monitoring"])


@router.post(
    "/ponds/{pondId}/readings",
    status_code=201,
    response_model=ReadingAccepted,
    summary="Record a quality-water measurement batch",
)
def create_reading(
    pondId: Annotated[str, Path(min_length=1, max_length=32)],
    payload: ReadingCreate,
    db: Annotated[Session, Depends(get_db)],
    request: Request,
    x_device_key: Annotated[str | None, Header(alias="X-Device-Key")] = None,
    x_operator_key: Annotated[str | None, Header(alias="X-Operator-Key")] = None,
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> ReadingAccepted:
    authorize_ingest(
        payload.source_type, x_device_key, x_operator_key, payload.device_id,
        payload.source_identifier, authorization, db, request
    )
    if hosted_enabled() and pondId == DEMO_POND_ID:
        raise HTTPException(status_code=403, detail="P001 accepts hosted synthetic telemetry only")
    if hybrid_do_enabled() and pondId == POND_ID and payload.source_type.value == "simulation":
        raise HTTPException(status_code=403, detail="Hybrid synthetic DO is managed by the hosted publisher")
    reading = save_reading(db, pondId, payload)
    return ReadingAccepted(
        readingId=reading.id,
        receivedAt=reading.received_at,
        validationStatus=reading.validation_status,
    )


@router.get(
    "/ponds",
    response_model=PondList,
    dependencies=[Depends(authorize_monitoring_read)],
)
def get_ponds(db: Annotated[Session, Depends(get_db)]) -> dict:
    return {"ponds": list_ponds(db)}


@router.get(
    "/ponds/{pondId}/readings/latest",
    response_model=LatestReadingResponse,
    dependencies=[Depends(authorize_monitoring_read)],
)
def get_latest(
    pondId: Annotated[str, Path(min_length=1, max_length=32)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return get_latest_readings(db, pondId)


@router.get(
    "/ponds/{pondId}/readings",
    response_model=ReadingHistoryResponse,
    dependencies=[Depends(authorize_monitoring_read)],
)
def get_history(
    pondId: Annotated[str, Path(min_length=1, max_length=32)],
    db: Annotated[Session, Depends(get_db)],
    from_at: Annotated[datetime | None, Query(alias="from")] = None,
    to_at: Annotated[datetime | None, Query(alias="to")] = None,
    parameterCode: Annotated[ParameterCode | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=2100)] = 50,
) -> dict:
    if (from_at is not None and (from_at.tzinfo is None or from_at.utcoffset() is None)) or (
        to_at is not None and (to_at.tzinfo is None or to_at.utcoffset() is None)
    ):
        raise HTTPException(status_code=422, detail="from and to must include timezone offsets")
    if from_at is not None and to_at is not None and from_at > to_at:
        raise HTTPException(status_code=422, detail="from must be before or equal to to")
    if limit > 100 and (not hosted_enabled() or pondId != DEMO_POND_ID
                        or parameterCode is None or from_at is None or to_at is None
                        or (to_at - from_at).total_seconds() > 7 * 86400):
        raise HTTPException(status_code=422, detail="Extended history requires a bounded P001 parameter window")
    return get_reading_history(db, pondId, from_at, to_at, parameterCode, limit)
