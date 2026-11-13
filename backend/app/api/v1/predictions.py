from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.core.ingest_auth import authorize_monitoring_read
from app.schemas.monitoring import ParameterCode
from app.schemas.predictions import PredictionList
from app.services.predictions import get_latest_predictions

router = APIRouter(tags=["Prediction"])


@router.get(
    "/ponds/{pondId}/predictions/latest",
    response_model=PredictionList,
    dependencies=[Depends(authorize_monitoring_read)],
)
def read_latest_predictions(
    pondId: Annotated[str, Path(min_length=1, max_length=32)],
    db: Annotated[Session, Depends(get_db)],
    parameterCode: Annotated[ParameterCode | None, Query()] = None,
) -> dict:
    return get_latest_predictions(db, pondId, parameterCode)
