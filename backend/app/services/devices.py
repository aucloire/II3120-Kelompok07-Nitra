import os
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Device, Pond, Reading


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def get_device_status(db: Session, pond_id: str) -> dict:
    if db.get(Pond, pond_id) is None:
        raise HTTPException(status_code=404, detail="Pond not found")

    max_age = int(os.getenv("NITRA_DEVICE_MAX_AGE_MINUTES", "60"))
    if not 1 <= max_age <= 1440:
        raise ValueError("NITRA_DEVICE_MAX_AGE_MINUTES must be between 1 and 1440")
    now = datetime.now(timezone.utc)

    devices = db.scalars(select(Device).where(Device.pond_id == pond_id).order_by(Device.id)).all()
    result = []
    for device in devices:
        reading = db.scalar(
            select(Reading)
            .where(
                Reading.pond_id == pond_id,
                Reading.device_id == device.id,
                Reading.source_type == "iot",
            )
            .order_by(Reading.received_at.desc(), Reading.id.desc())
            .limit(1)
        )
        received_at = _utc(reading.received_at) if reading else None
        recorded_at = _utc(reading.recorded_at) if reading else None
        if recorded_at is None:
            freshness = "missing"
        elif now - timedelta(minutes=max_age) <= recorded_at <= now + timedelta(minutes=5):
            freshness = "fresh"
        else:
            freshness = "stale"
        result.append(
            {
                "deviceId": device.id,
                "connectionStatus": "unknown" if device.is_active else "disabled",
                "isActive": device.is_active,
                "lastSeenAt": received_at,
                "lastRecordedAt": recorded_at,
                "dataFreshnessStatus": freshness,
                "lastReadingValidationStatus": reading.validation_status if reading else "unavailable",
                "statusBasis": "iot_reading_activity" if reading else "no_iot_readings",
            }
        )
    return {"pondId": pond_id, "devices": result}
