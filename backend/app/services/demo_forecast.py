"""Restrict demonstration forecasts to fresh, traceable synthetic measurement history."""

import os
import re
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import app_env, hosted_enabled
from app.core.hybrid import (
    DEMO_POND_ID,
    DEMO_POND_NAME,
    DEMO_SOURCE_ID,
    DO_SOURCE_ID,
    POND_ID,
)
from app.models import (
    Aerator,
    Measurement,
    MeasurementEvidence,
    Pond,
    Prediction,
    Reading,
    SimulationState,
)
from app.services.demo_aerator import safe_demo_aerator
from app.services.monitoring import _utc

DEMO_SOURCES = {POND_ID: DO_SOURCE_ID, DEMO_POND_ID: DEMO_SOURCE_ID}
HISTORY_POINTS = 12
INTERVAL = timedelta(minutes=5)
TOLERANCE = timedelta(seconds=30)
MAX_AGE = timedelta(minutes=5)
UNITS = {"DO": "mg/L", "PH": None, "TEMPERATURE": "°C"}
MAX_VALUES = {"DO": 40, "PH": 14, "TEMPERATURE": 40}


def enabled() -> bool:
    return app_env() == "development" and os.getenv("NITRA_ENABLE_DEMO_FORECASTS") == "1"


def demo_version(version: str, parameter_code: str = "DO") -> bool:
    return parameter_code in UNITS and re.fullmatch(
        rf"demo-{parameter_code.lower()}-(?:ridge|random-forest)-v1-[0-9a-f]{{12}}", version
    ) is not None


def demonstration_model(version: str) -> bool:
    return version.startswith(("demo-do-", "demo-ph-", "demo-temperature-"))


def history(db: Session, now: datetime, pond_id: str = POND_ID, parameter_code: str = "DO") -> dict:
    """Read newest parameter measurements before any filtering, then fail closed."""
    if parameter_code not in UNITS or (parameter_code != "DO" and pond_id != DEMO_POND_ID):
        raise ValueError("Invalid demonstration parameter scope")
    unit = UNITS[parameter_code]
    hosted = (hosted_enabled() and pond_id == DEMO_POND_ID
              and db.get(SimulationState, DEMO_POND_ID) is not None)
    if not enabled() and not hosted:
        raise ValueError("Demonstration forecasting is disabled")
    source_id = DEMO_SOURCES.get(pond_id)
    pond = db.get(Pond, pond_id)
    if (source_id is None or pond is None or not pond.is_active
            or (pond_id == DEMO_POND_ID and pond.name != DEMO_POND_NAME)):
        raise ValueError("Invalid demonstration forecast scope or inactive pond")
    if pond_id == DEMO_POND_ID:
        aerators = db.scalars(select(Aerator).where(Aerator.pond_id == pond_id)).all()
        if len(aerators) != 1 or not safe_demo_aerator(aerators[0]):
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
        .where(Reading.pond_id == pond_id, Measurement.parameter_code == parameter_code)
        .order_by(Reading.recorded_at.desc(), Reading.received_at.desc(), Measurement.id.desc())
        .limit(HISTORY_POINTS)
    ).all()
    if len(rows) != HISTORY_POINTS:
        raise ValueError(f"Twelve stored {parameter_code} readings are required")
    readings = []
    for reading, measurement, evidence in reversed(rows):
        stamp = _utc(reading.recorded_at)
        if (
            reading.source_type != "simulation" or reading.source_identifier != source_id
            or reading.device_id is not None or reading.validation_status != "valid"
            or measurement.validation_status != "valid" or measurement.unit != unit
            or evidence is None or evidence.record_kind != "direct_input"
            or evidence.quality_status != "simulated" or evidence.declared_unit_token != unit
            or evidence.quality_signals != ["simulated_source"]
            or not measurement.value.is_finite() or not 0 <= measurement.value <= MAX_VALUES[parameter_code]
            or stamp > now
        ):
            raise ValueError(f"Incompatible {parameter_code} measurement or provenance")
        readings.append({
            "readingId": reading.id, "recordedAt": stamp.isoformat(),
            "parameterCode": parameter_code, "value": float(measurement.value), "unit": unit,
            "sourceType": "simulation", "sourceIdentifier": source_id,
            "deviceId": None, "validationStatus": "valid",
        })
    stamps = [_utc(row[0].recorded_at) for row in reversed(rows)]
    origin = stamps[-1]
    if now - origin > MAX_AGE:
        raise ValueError(f"Synthetic {parameter_code} history is stale")
    for i, stamp in enumerate(stamps):
        if abs(stamp - (origin - INTERVAL * (HISTORY_POINTS - 1 - i))) > TOLERANCE:
            raise ValueError(f"{parameter_code} history is not on the five-minute grid")
        if i and abs(stamp - stamps[i - 1] - INTERVAL) > TOLERANCE:
            raise ValueError(f"{parameter_code} history has missing or duplicate intervals")
    return {"pondId": pond_id, "readings": readings}


def current_demo_prediction(db: Session, prediction: Prediction, now: datetime) -> bool:
    if (
        prediction.pond_id not in DEMO_SOURCES
        or not demo_version(prediction.model_version, prediction.parameter_code)
        or prediction.horizon_minutes != 60
    ):
        return False
    try:
        latest = history(db, now, prediction.pond_id, prediction.parameter_code)["readings"][-1]
    except ValueError:
        return False
    origin = datetime.fromisoformat(latest["recordedAt"])
    return (
        latest["readingId"] == prediction.source_reading_id
        and origin <= _utc(prediction.generated_at) <= origin + timedelta(seconds=60)
        and _utc(prediction.target_at) == origin + timedelta(hours=1)
    )
