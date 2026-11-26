"""Restrict demonstration forecasts to fresh, traceable synthetic DO history."""

import os
import re
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import app_env
from app.core.hybrid import (
    DEMO_POND_ID,
    DEMO_POND_NAME,
    DEMO_SOURCE_ID,
    DO_SOURCE_ID,
    POND_ID,
)
from app.models import Aerator, Measurement, MeasurementEvidence, Pond, Prediction, Reading
from app.services.monitoring import _utc

DEMO_SOURCES = {POND_ID: DO_SOURCE_ID, DEMO_POND_ID: DEMO_SOURCE_ID}
HISTORY_POINTS = 12
INTERVAL = timedelta(minutes=5)
TOLERANCE = timedelta(seconds=30)
MAX_AGE = timedelta(minutes=5)
VERSION = re.compile(r"demo-do-(?:ridge|random-forest)-v1-[0-9a-f]{12}")


def enabled() -> bool:
    return app_env() == "development" and os.getenv("NITRA_ENABLE_DEMO_FORECASTS") == "1"


def demo_version(version: str) -> bool:
    return VERSION.fullmatch(version) is not None


def history(db: Session, now: datetime, pond_id: str = POND_ID) -> dict:
    """Read newest DO measurements before any filtering, then fail closed."""
    if not enabled():
        raise ValueError("Demonstration forecasting is disabled")
    source_id = DEMO_SOURCES.get(pond_id)
    pond = db.get(Pond, pond_id)
    if (source_id is None or pond is None or not pond.is_active
            or (pond_id == DEMO_POND_ID and pond.name != DEMO_POND_NAME)):
        raise ValueError("Invalid demonstration forecast scope or inactive pond")
    if pond_id == DEMO_POND_ID:
        aerators = db.scalars(select(Aerator).where(Aerator.pond_id == pond_id)).all()
        if (len(aerators) != 1 or aerators[0].id != "AER-001"
                or aerators[0].connection_status not in {"unknown", "disconnected"}
                or aerators[0].confirmation_level != "unavailable"
                or aerators[0].physical_state_verified):
            raise ValueError("Synthetic forecast requires an unconnected demo aerator")
        if db.scalar(select(Reading.id).where(
            Reading.pond_id == pond_id, Reading.source_type == "iot"
        ).limit(1)) is not None:
            raise ValueError("Synthetic forecast cannot use a pond with physical-source history")
    # Include invalid, future, duplicate and legacy rows so they cannot be skipped.
    rows = db.execute(
        select(Reading, Measurement, MeasurementEvidence)
        .join(Measurement, Measurement.reading_id == Reading.id)
        .outerjoin(MeasurementEvidence, MeasurementEvidence.measurement_id == Measurement.id)
        .where(Reading.pond_id == pond_id, Measurement.parameter_code == "DO")
        .order_by(Reading.recorded_at.desc(), Reading.received_at.desc(), Measurement.id.desc())
        .limit(HISTORY_POINTS)
    ).all()
    if len(rows) != HISTORY_POINTS:
        raise ValueError("Twelve stored DO readings are required")
    readings = []
    for reading, measurement, evidence in reversed(rows):
        stamp = _utc(reading.recorded_at)
        if (
            reading.source_type != "simulation" or reading.source_identifier != source_id
            or reading.device_id is not None or reading.validation_status != "valid"
            or measurement.validation_status != "valid" or measurement.unit != "mg/L"
            or evidence is None or evidence.record_kind != "direct_input"
            or evidence.quality_status != "simulated" or evidence.declared_unit_token != "mg/L"
            or evidence.quality_signals != ["simulated_source"]
            or not measurement.value.is_finite() or not 0 <= measurement.value <= 40
            or stamp > now
        ):
            raise ValueError("Incompatible DO measurement or provenance")
        readings.append({
            "readingId": reading.id, "recordedAt": stamp.isoformat(),
            "parameterCode": "DO", "value": float(measurement.value), "unit": "mg/L",
            "sourceType": "simulation", "sourceIdentifier": source_id,
            "deviceId": None, "validationStatus": "valid",
        })
    stamps = [_utc(row[0].recorded_at) for row in reversed(rows)]
    origin = stamps[-1]
    if now - origin > MAX_AGE:
        raise ValueError("Synthetic DO history is stale")
    for i, stamp in enumerate(stamps):
        if abs(stamp - (origin - INTERVAL * (HISTORY_POINTS - 1 - i))) > TOLERANCE:
            raise ValueError("DO history is not on the five-minute grid")
        if i and abs(stamp - stamps[i - 1] - INTERVAL) > TOLERANCE:
            raise ValueError("DO history has missing or duplicate intervals")
    return {"pondId": pond_id, "readings": readings}


def current_demo_prediction(db: Session, prediction: Prediction, now: datetime) -> bool:
    if (
        prediction.pond_id not in DEMO_SOURCES or prediction.parameter_code != "DO"
        or not demo_version(prediction.model_version) or prediction.horizon_minutes != 60
    ):
        return False
    try:
        latest = history(db, now, prediction.pond_id)["readings"][-1]
    except ValueError:
        return False
    origin = datetime.fromisoformat(latest["recordedAt"])
    return (
        latest["readingId"] == prediction.source_reading_id
        and origin <= _utc(prediction.generated_at) <= origin + timedelta(seconds=60)
        and _utc(prediction.target_at) == origin + timedelta(hours=1)
    )
