"""Restrict demonstration forecasts to fresh, traceable synthetic DO history."""

import os
import re
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import app_env
from app.core.hybrid import DO_SOURCE_ID, POND_ID
from app.models import Measurement, MeasurementEvidence, Pond, Prediction, Reading
from app.services.monitoring import _utc

HISTORY_POINTS = 12
INTERVAL = timedelta(minutes=5)
TOLERANCE = timedelta(seconds=30)
MAX_AGE = timedelta(minutes=5)
VERSION = re.compile(r"demo-do-(?:ridge|random-forest)-v1-[0-9a-f]{12}")


def enabled() -> bool:
    return app_env() == "development" and os.getenv("NITRA_ENABLE_DEMO_FORECASTS") == "1"


def demo_version(version: str) -> bool:
    return VERSION.fullmatch(version) is not None


def history(db: Session, now: datetime) -> dict:
    """Read newest DO measurements before any filtering, then fail closed."""
    if not enabled():
        raise ValueError("Demonstration forecasting is disabled")
    pond = db.get(Pond, POND_ID)
    if pond is None or not pond.is_active:
        raise ValueError("Hybrid demonstration pond is unavailable")
    # Include invalid, future, duplicate and legacy rows so they cannot be skipped.
    rows = db.execute(
        select(Reading, Measurement, MeasurementEvidence)
        .join(Measurement, Measurement.reading_id == Reading.id)
        .outerjoin(MeasurementEvidence, MeasurementEvidence.measurement_id == Measurement.id)
        .where(Reading.pond_id == POND_ID, Measurement.parameter_code == "DO")
        .order_by(Reading.recorded_at.desc(), Reading.received_at.desc(), Measurement.id.desc())
        .limit(HISTORY_POINTS)
    ).all()
    if len(rows) != HISTORY_POINTS:
        raise ValueError("Twelve stored DO readings are required")
    readings = []
    for reading, measurement, evidence in reversed(rows):
        stamp = _utc(reading.recorded_at)
        if (
            reading.source_type != "simulation" or reading.source_identifier != DO_SOURCE_ID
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
            "sourceType": "simulation", "sourceIdentifier": DO_SOURCE_ID,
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
    return {"pondId": POND_ID, "readings": readings}


def current_demo_prediction(db: Session, prediction: Prediction, now: datetime) -> bool:
    if (
        prediction.pond_id != POND_ID or prediction.parameter_code != "DO"
        or not demo_version(prediction.model_version) or prediction.horizon_minutes != 60
    ):
        return False
    try:
        latest = history(db, now)["readings"][-1]
    except ValueError:
        return False
    origin = datetime.fromisoformat(latest["recordedAt"])
    return (
        latest["readingId"] == prediction.source_reading_id
        and origin <= _utc(prediction.generated_at) <= origin + timedelta(seconds=60)
        and _utc(prediction.target_at) == origin + timedelta(hours=1)
    )
