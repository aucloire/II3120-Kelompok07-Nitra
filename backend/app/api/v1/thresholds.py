from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.ingest_auth import authorize_monitoring_read, authorize_threshold_write
from app.core.security import Principal
from app.schemas.thresholds import (
    ThresholdPatchRequest,
    ThresholdPatchResponse,
    ThresholdResponse,
)
from app.services.thresholds import get_thresholds, patch_thresholds

router = APIRouter(tags=["Actual Water Quality Assessment"])


@router.get(
    "/ponds/{pondId}/thresholds",
    response_model=ThresholdResponse,
    dependencies=[Depends(authorize_monitoring_read)],
)
def read_thresholds(
    pondId: Annotated[str, Path(min_length=1, max_length=32)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return get_thresholds(db, pondId)


@router.patch(
    "/ponds/{pondId}/thresholds",
    response_model=ThresholdPatchResponse,
)
def update_thresholds(
    pondId: Annotated[str, Path(min_length=1, max_length=32)],
    payload: ThresholdPatchRequest,
    db: Annotated[Session, Depends(get_db)],
    actor: Annotated[Principal, Depends(authorize_threshold_write)],
) -> dict:
    return patch_thresholds(db, pondId, payload, actor.actor_user_id)
