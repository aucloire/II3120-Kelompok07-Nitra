from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.ingest_auth import authorize_monitoring_read, authorize_threshold_write
from app.schemas.context import ContextPatch, ContextResponse
from app.services.context import get_pond_context, patch_pond_context

router = APIRouter(tags=["Culture Context"])


@router.get(
    "/ponds/{pondId}/context",
    response_model=ContextResponse,
    dependencies=[Depends(authorize_monitoring_read)],
)
def read_context(
    pondId: Annotated[str, Path(min_length=1, max_length=32)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return get_pond_context(db, pondId)


@router.patch(
    "/ponds/{pondId}/context",
    response_model=ContextResponse,
    dependencies=[Depends(authorize_threshold_write)],
)
def update_context(
    pondId: Annotated[str, Path(min_length=1, max_length=32)],
    payload: ContextPatch,
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return patch_pond_context(db, pondId, payload)
