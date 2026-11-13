from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.monitoring import ParameterCode, SourceType


class ActualSourceReference(BaseModel):
    type: Literal["reading"]
    readingId: str
    parameterCode: ParameterCode
    recordedAt: datetime
    sourceType: SourceType


class AlertItem(BaseModel):
    alertId: str
    alertType: Literal["actual", "predictive"]
    parameterCode: ParameterCode
    severity: Literal["warning"]
    triggeredAt: datetime
    targetAt: datetime | None
    status: Literal["active", "resolved"]
    sourceReference: ActualSourceReference


class AlertList(BaseModel):
    pondId: str
    alerts: list[AlertItem]


class RecommendationItem(BaseModel):
    recommendationId: str
    status: Literal["available"]
    actionType: Literal["recheck", "evaluate_aeration"]
    reason: str
    relatedAlertIds: list[str]
    description: str


class RecommendationList(BaseModel):
    pondId: str
    recommendations: list[RecommendationItem]
