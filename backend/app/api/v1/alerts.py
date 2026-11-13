from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.ingest_auth import authorize_monitoring_read
from app.schemas.alerts import AlertList, RecommendationList
from app.schemas.monitoring import ParameterCode
from app.services.alerts import get_alerts, get_recommendations

router = APIRouter(tags=["Alert and Recommendation"])


@router.get(
    "/ponds/{pondId}/alerts",
    response_model=AlertList,
    dependencies=[Depends(authorize_monitoring_read)],
)
def read_alerts(
    pondId: Annotated[str, Path(min_length=1, max_length=32)],
    db: Annotated[Session, Depends(get_db)],
    alert_type: Annotated[Literal["actual", "predictive"] | None, Query(alias="type")] = None,
    status: Annotated[Literal["active", "resolved", "all"], Query()] = "active",
    parameterCode: Annotated[ParameterCode | None, Query()] = None,
    from_at: Annotated[datetime | None, Query(alias="from")] = None,
    to_at: Annotated[datetime | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict:
    if (from_at is not None and (from_at.tzinfo is None or from_at.utcoffset() is None)) or (
        to_at is not None and (to_at.tzinfo is None or to_at.utcoffset() is None)
    ):
        raise HTTPException(status_code=422, detail="from and to must include timezone offsets")
    if from_at is not None and to_at is not None and from_at > to_at:
        raise HTTPException(status_code=422, detail="from must be before or equal to to")
    return get_alerts(db, pondId, alert_type, status, parameterCode, from_at, to_at, limit)


@router.get(
    "/ponds/{pondId}/recommendations",
    response_model=RecommendationList,
    dependencies=[Depends(authorize_monitoring_read)],
)
def read_recommendations(
    pondId: Annotated[str, Path(min_length=1, max_length=32)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return get_recommendations(db, pondId)
