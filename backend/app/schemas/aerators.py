from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AeratorCommandCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    target_state: Literal["on", "off"] = Field(alias="targetState")
    reason: str = Field(min_length=1, max_length=500)
    related_action_id: str | None = Field(
        default=None, alias="relatedActionId", min_length=1, max_length=36
    )

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("reason must not be blank")
        return value


class CommandAccepted(BaseModel):
    commandId: str
    aeratorId: str
    targetState: Literal["on", "off"]
    commandStatus: Literal["queued", "dispatched", "executed", "failed", "expired"]
    createdAt: datetime


class AeratorStatus(BaseModel):
    aeratorId: str
    connectionStatus: Literal["unknown", "connected", "disconnected"]
    reportedState: Literal["unknown", "on", "off"]
    lastReportedAt: datetime | None
    confirmationLevel: Literal["unavailable", "controller_reported", "physical_verified"]
    physicalStateVerified: bool


class CommandStatus(BaseModel):
    commandId: str
    aeratorId: str
    targetState: Literal["on", "off"]
    commandStatus: Literal["queued", "dispatched", "executed", "failed", "expired"]
    confirmationLevel: Literal["unavailable", "controller_reported", "physical_verified"]
    relatedActionId: str | None
    createdAt: datetime
    updatedAt: datetime
    expiresAt: datetime
