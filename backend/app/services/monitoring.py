"""Persist monitoring readings while retaining original values and validation status."""

import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models import Device, Measurement, Pond, Reading, Threshold
from app.schemas.monitoring import EXPECTED_UNITS, ParameterCode, ReadingCreate, SourceType

# Engineering plausibility checks for malformed/outlier sensor values.
# These are NOT safe aquaculture operating thresholds; those belong to `thresholds`.
PLAUSIBLE_RANGES: dict[ParameterCode, tuple[Decimal, Decimal]] = {
    ParameterCode.DO: (Decimal("0"), Decimal("40")),
    ParameterCode.PH: (Decimal("0"), Decimal("14")),
    ParameterCode.TEMPERATURE: (Decimal("-5"), Decimal("60")),
    ParameterCode.SALINITY: (Decimal("0"), Decimal("70")),
}
MAX_FUTURE_SKEW = timedelta(minutes=5)


def save_reading(
    db: Session, pond_id: str, payload: ReadingCreate, *, commit: bool = True,
    evaluate_alerts: bool = True,
) -> Reading:
    """Persist one reading, or join a caller-managed internal transaction."""
    pond = db.get(Pond, pond_id)
    if pond is None:
        raise HTTPException(status_code=404, detail="Pond not found")
    if not pond.is_active:
        raise HTTPException(status_code=409, detail="Pond is inactive")

    from app.core.config import hosted_enabled
    from app.core.hybrid import DEMO_POND_ID, DEMO_SOURCE_ID, allowed_hybrid_reading

    if not allowed_hybrid_reading(pond_id, payload):
        raise HTTPException(status_code=422, detail="Demonstration pond/source/parameter mismatch")
    hosted_pond = hosted_enabled() and pond_id == DEMO_POND_ID
    if hosted_pond and (payload.source_type is not SourceType.SIMULATION
                        or payload.source_identifier != DEMO_SOURCE_ID
                        or {item.parameter_code for item in payload.measurements} != {
                            ParameterCode.DO, ParameterCode.PH, ParameterCode.TEMPERATURE}):
        raise HTTPException(status_code=403, detail="P001 requires complete hosted synthetic telemetry")
    if not evaluate_alerts and not hosted_pond:
        raise ValueError("Skipping historical alert processing is restricted to hosted P001")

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
        db.flush()
        from app.services.measurement_evidence import make_measurement_evidence

        for item, input_measurement in zip(items, payload.measurements, strict=True):
            db.add(make_measurement_evidence(item, input_measurement, payload))
        db.flush()  # Evidence and measurements commit (or roll back) together.
        from app.services.alerts import process_actual_alerts

        if evaluate_alerts:
            process_actual_alerts(db, reading, items)
        if commit:
            db.commit()
        else:
            db.flush()
        db.refresh(reading)
    except Exception:
        db.rollback()
        raise
    return reading


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _require_pond(db: Session, pond_id: str) -> None:
    if db.get(Pond, pond_id) is None:
        raise HTTPException(status_code=404, detail="Pond not found")


def list_ponds(db: Session) -> list[dict]:
    ponds = db.scalars(select(Pond).where(Pond.is_active.is_(True)).order_by(Pond.id)).all()
    return [
        {"pondId": pond.id, "pondName": pond.name, "commodity": pond.commodity}
        for pond in ponds
    ]


def reading_max_age_minutes() -> int:
    max_age_minutes = int(os.getenv("NITRA_READING_MAX_AGE_MINUTES", "60"))
    if not 1 <= max_age_minutes <= 1440:
        raise ValueError("NITRA_READING_MAX_AGE_MINUTES must be between 1 and 1440")
    return max_age_minutes


def latest_reading_snapshot(
    db: Session, pond_id: str, max_age_minutes: int
) -> tuple[list[dict], Decimal | None]:
    """Read latest values and their bounds together for an already validated pond."""
    rank = func.row_number().over(
        partition_by=Measurement.parameter_code,
        order_by=(Reading.recorded_at.desc(), Reading.received_at.desc(), Measurement.id.desc()),
    ).label("rank")
    ranked = (
        select(
            Measurement.parameter_code,
            Measurement.value,
            Measurement.unit,
            Measurement.validation_status,
            Reading.recorded_at,
            Reading.source_type,
            rank,
        )
        .join(Reading, Measurement.reading_id == Reading.id)
        .where(Reading.pond_id == pond_id)
        .subquery()
    )
    query = (
        select(
            ranked,
            Threshold.id.label("threshold_id"),
            Threshold.min_value.label("min_value"),
            Threshold.max_value.label("max_value"),
        )
        .outerjoin(
            Threshold,
            and_(
                Threshold.pond_id == pond_id,
                Threshold.parameter_code == ranked.c.parameter_code,
            ),
        )
        .where(ranked.c.rank == 1)
    )
    latest = {row["parameter_code"]: row for row in db.execute(query).mappings()}
    now = datetime.now(timezone.utc)
    readings = []
    for code, unit in EXPECTED_UNITS.items():
        row = latest.get(code.value)
        if row is None:
            readings.append(
                {
                    "parameterCode": code,
                    "value": None,
                    "unit": unit,
                    "recordedAt": None,
                    "sourceType": None,
                    "validationStatus": "unavailable",
                    "freshnessStatus": "unavailable",
                    "parameterStatus": "unavailable",
                }
            )
            continue

        recorded_at = _utc(row["recorded_at"])
        fresh = now - timedelta(minutes=max_age_minutes) <= recorded_at <= now + MAX_FUTURE_SKEW
        freshness_status = "fresh" if fresh else "stale"
        parameter_status = "unavailable"
        if row["validation_status"] == "valid" and fresh and row["threshold_id"] is not None:
            minimum, maximum = row["min_value"], row["max_value"]
            outside = (minimum is not None and row["value"] < minimum) or (
                maximum is not None and row["value"] > maximum
            )
            parameter_status = "warning" if outside else "normal"

        readings.append(
            {
                "parameterCode": code,
                "value": float(row["value"]),
                "unit": row["unit"],
                "recordedAt": recorded_at,
                "sourceType": row["source_type"],
                "validationStatus": row["validation_status"],
                "freshnessStatus": freshness_status,
                "parameterStatus": parameter_status,
            }
        )
    do = latest.get(ParameterCode.DO.value)
    return readings, do["min_value"] if do is not None else None


def get_latest_readings(db: Session, pond_id: str) -> dict:
    _require_pond(db, pond_id)
    readings, _ = latest_reading_snapshot(db, pond_id, reading_max_age_minutes())
    return {"pondId": pond_id, "readings": readings}


def get_reading_history(
    db: Session,
    pond_id: str,
    start: datetime | None,
    end: datetime | None,
    parameter_code: ParameterCode | None,
    limit: int,
) -> dict:
    _require_pond(db, pond_id)
    query = select(Measurement, Reading).join(Reading, Measurement.reading_id == Reading.id)
    query = query.where(Reading.pond_id == pond_id)
    if start is not None:
        query = query.where(Reading.recorded_at >= _utc(start))
    if end is not None:
        query = query.where(Reading.recorded_at <= _utc(end))
    if parameter_code is not None:
        query = query.where(Measurement.parameter_code == parameter_code.value)
    query = query.order_by(
        Reading.recorded_at.desc(), Reading.received_at.desc(), Measurement.id.desc()
    ).limit(limit)
    results = db.execute(query).all()
    return {
        "readings": [
            {
                "readingId": reading.id,
                "parameterCode": measurement.parameter_code,
                "value": float(measurement.value),
                "unit": measurement.unit,
                "recordedAt": _utc(reading.recorded_at),
                "sourceType": reading.source_type,
                "deviceId": reading.device_id,
                "sourceIdentifier": reading.source_identifier,
                "validationStatus": measurement.validation_status,
            }
            for measurement, reading in results
        ]
    }
