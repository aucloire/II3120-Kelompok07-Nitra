from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ActionStatus = Literal["pending", "assigned", "in_progress", "completed", "cancelled"]
EvaluationStatus = Literal["pending", "unavailable", "improved", "unchanged", "worsened"]


class ActionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    decision_type: str = Field(alias="decisionType", min_length=1, max_length=60, pattern=r"^[a-z][a-z0-9_]*$")
    action_type: str | None = Field(
        default=None, alias="actionType", min_length=1, max_length=60, pattern=r"^[a-z][a-z0-9_]*$"
    )
    assignee_id: str | None = Field(default=None, alias="assigneeId", min_length=1, max_length=36)
    alert_id: str | None = Field(default=None, alias="alertId", min_length=1, max_length=36)
    notes: str | None = Field(default=None, max_length=2000)


class ActionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    status: ActionStatus | None = None
    performed_at: datetime | None = Field(default=None, alias="performedAt")
    aerator_id: str | None = Field(default=None, alias="aeratorId", min_length=1, max_length=32)
    aerator_command_id: str | None = Field(default=None, alias="aeratorCommandId", min_length=1, max_length=36)
    recheck_reading_id: str | None = Field(default=None, alias="recheckReadingId", min_length=1, max_length=36)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("performed_at")
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("performedAt must include a timezone offset")
        return value

    @model_validator(mode="after")
    def require_changes(self):
        if not self.model_fields_set:
            raise ValueError("At least one field must be supplied")
        if self.status is None and "status" in self.model_fields_set:
            raise ValueError("status cannot be null")
        return self


class ActionCreated(BaseModel):
    actionId: str
    decisionType: str
    actionType: str | None
    assigneeId: str | None
    status: ActionStatus
    createdAt: datetime


class ActionChanged(BaseModel):
    actionId: str
    status: ActionStatus
    performedAt: datetime | None
    recheckReadingId: str | None
    evaluationStatus: EvaluationStatus
    updatedAt: datetime


class ActionEventResponse(BaseModel):
    eventType: Literal["created", "updated"]
    status: ActionStatus
    actorRole: Literal["manager_key", "operator_key", "manager", "operator"]
    actorUserId: str | None = None
    actorUsername: str | None = None
    notes: str | None
    createdAt: datetime


class ActionRecord(BaseModel):
    actionId: str
    decisionType: str
    actionType: str | None
    assigneeId: str | None
    alertId: str | None
    alertType: str | None = None
    alertParameterCode: str | None = None
    assigneeUsername: str | None = None
    status: ActionStatus
    notes: str | None
    aeratorId: str | None
    aeratorCommandId: str | None
    performedAt: datetime | None
    recheckReadingId: str | None
    evaluationStatus: EvaluationStatus
    evaluationParameterCode: str | None
    evaluationBeforeValue: float | None
    evaluationAfterValue: float | None
    createdAt: datetime
    updatedAt: datetime
    events: list[ActionEventResponse]


class ActionHistory(BaseModel):
    pondId: str
    actions: list[ActionRecord]
