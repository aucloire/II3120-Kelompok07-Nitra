from typing import Annotated

from fastapi import APIRouter, Depends, Path
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.ingest_auth import authorize_monitoring_read
from app.schemas.devices import DeviceStatusResponse
from app.services.devices import get_device_status

router = APIRouter(tags=["Device Monitoring"])


@router.get(
    "/ponds/{pondId}/devices/status",
    response_model=DeviceStatusResponse,
    dependencies=[Depends(authorize_monitoring_read)],
)
def read_device_status(
    pondId: Annotated[str, Path(min_length=1, max_length=32)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return get_device_status(db, pondId)
