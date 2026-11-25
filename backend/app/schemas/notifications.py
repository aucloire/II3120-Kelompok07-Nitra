from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class NotificationItem(BaseModel):
    notificationId: str
    kind: Literal["alert", "command", "treatment"]
    pondId: str
    pondName: str
    createdAt: datetime
    read: bool
    alertType: str | None = None
    parameterCode: str | None = None
    alertStatus: str | None = None
    targetAt: datetime | None = None
    aeratorId: str | None = None
    commandId: str | None = None
    targetState: str | None = None
    commandStatus: str | None = None
    reason: str | None = None
    requestedBy: str | None = None
    requesterRole: str | None = None
    actionId: str | None = None
    actionType: str | None = None
    treatmentEvent: Literal["assigned", "completed"] | None = None
    treatmentStatus: str | None = None
    actorUsername: str | None = None
    assigneeUsername: str | None = None


class NotificationFeed(BaseModel):
    notifications: list[NotificationItem]
    unreadCount: int
    limit: int


class NotificationReadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notificationIds: list[str] = Field(min_length=1, max_length=100)
