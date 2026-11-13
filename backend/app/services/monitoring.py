"""Persist monitoring readings while retaining original values and validation status."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Device, Measurement, Pond, Reading
from app.schemas.monitoring import ParameterCode, ReadingCreate, SourceType

# Engineering plausibility checks for malformed/outlier sensor values.
# These are NOT safe aquaculture operating thresholds; those belong to `thresholds`.
PLAUSIBLE_RANGES: dict[ParameterCode, tuple[Decimal, Decimal]] = {
    ParameterCode.DO: (Decimal("0"), Decimal("40")),
    ParameterCode.PH: (Decimal("0"), Decimal("14")),
    ParameterCode.TEMPERATURE: (Decimal("-5"), Decimal("60")),
    ParameterCode.SALINITY: (Decimal("0"), Decimal("70")),
}
MAX_FUTURE_SKEW = timedelta(minutes=5)


def save_reading(db: Session, pond_id: str, payload: ReadingCreate) -> Reading:
    """Persist one reading and its (possibly partial) set of measurements atomically."""
    pond = db.get(Pond, pond_id)
    if pond is None:
        raise HTTPException(status_code=404, detail="Pond not found")
    if not pond.is_active:
        raise HTTPException(status_code=409, detail="Pond is inactive")

    if payload.source_type is SourceType.IOT:
        device = db.get(Device, payload.device_id)
        if device is None or device.pond_id != pond_id:
            raise HTTPException(status_code=422, detail="Unregistered device for this pond")
        if not device.is_active:
            raise HTTPException(status_code=409, detail="Device is inactive")

    recorded_at_utc = payload.recorded_at.astimezone(timezone.utc)
    timestamp_invalid = recorded_at_utc > datetime.now(timezone.utc) + MAX_FUTURE_SKEW
    items: list[Measurement] = []
    for measurement in payload.measurements:
        min_value, max_value = PLAUSIBLE_RANGES[measurement.parameter_code]
        reason = None
        if timestamp_invalid:
            reason = "recorded_at_too_far_in_future"
        elif not (min_value <= measurement.value <= max_value):
            reason = "outside_plausible_range"

        items.append(
            Measurement(
                parameter_code=measurement.parameter_code.value,
                value=measurement.value,
                unit=measurement.unit,
                validation_status="invalid" if reason else "valid",
                validation_reason=reason,
            )
        )

    batch_status = "invalid" if any(m.validation_status == "invalid" for m in items) else "valid"
    reading = Reading(
        pond_id=pond_id,
        device_id=payload.device_id,
        source_type=payload.source_type.value,
        source_identifier=payload.source_identifier,
        recorded_at=recorded_at_utc,
        validation_status=batch_status,
    )

    try:
        db.add(reading)
        db.flush()  # Generate reading.id before assigning each measurement's FK.
        for item in items:
            item.reading_id = reading.id
            db.add(item)
        db.commit()
        db.refresh(reading)
    except Exception:
        db.rollback()
        raise
    return reading
