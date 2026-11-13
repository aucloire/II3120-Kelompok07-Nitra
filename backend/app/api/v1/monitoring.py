"""POST /ponds/{pondId}/readings."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.ingest_auth import authorize_ingest
from app.schemas.monitoring import ReadingAccepted, ReadingCreate
from app.services.monitoring import save_reading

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
    x_device_key: Annotated[str | None, Header(alias="X-Device-Key")] = None,
    x_operator_key: Annotated[str | None, Header(alias="X-Operator-Key")] = None,
) -> ReadingAccepted:
    authorize_ingest(payload.source_type, x_device_key, x_operator_key)
    reading = save_reading(db, pondId, payload)
    return ReadingAccepted(
        readingId=reading.id,
        receivedAt=reading.received_at,
        validationStatus=reading.validation_status,
    )
