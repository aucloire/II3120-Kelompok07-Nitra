from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class DeviceStatusItem(BaseModel):
    deviceId: str
    connectionStatus: Literal["unknown", "disabled"]
    isActive: bool
    lastSeenAt: datetime | None
    lastRecordedAt: datetime | None
    dataFreshnessStatus: Literal["fresh", "stale", "missing"]
    lastReadingValidationStatus: Literal["valid", "invalid", "pending", "unavailable"]
    statusBasis: Literal["iot_reading_activity", "no_iot_readings"]


class DeviceStatusResponse(BaseModel):
    pondId: str
    devices: list[DeviceStatusItem]
