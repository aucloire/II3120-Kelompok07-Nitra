from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.monitoring import ParameterCode


class PredictionItem(BaseModel):
    parameterCode: ParameterCode
    predictedValue: float | None
    unit: str | None
    generatedAt: datetime | None
    targetAt: datetime | None
    horizonMinutes: int
    modelVersion: str | None
    predictionStatus: Literal["valid", "unavailable"]
    riskStatus: Literal["normal", "warning", "unavailable"]


class PredictionList(BaseModel):
    pondId: str
    predictions: list[PredictionItem]
