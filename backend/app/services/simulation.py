"""Bounded, serialized execution for the reserved synthetic demonstration pond."""

import logging
import math
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import hosted_enabled, hybrid_do_enabled, validate_hosted_config
from app.core.hybrid import (
    DEMO_POND_ID,
    DEMO_POND_NAME,
    DEMO_SOURCE_ID,
    DEVICE_ID,
    DO_SOURCE_ID,
    POND_ID,
    POND_NAME,
)
from app.models import (
    Aerator,
    AeratorCommand,
    Device,
    Measurement,
    MeasurementEvidence,
    Pond,
    Prediction,
    Reading,
    SimulationState,
)
from app.schemas.monitoring import ParameterCode, ReadingCreate
from app.services import demo_aerator
from app.services.aerators import PENDING_STATUSES
from app.services.demo_forecast import history
from app.services.model_inference import CODES, forecast_value, load_forest
from app.services.monitoring import _utc, save_reading
from app.services.predictions import record_prediction
from app.services.synthetic_telemetry import CYCLE_LENGTH, INTERVAL, MODES, due_times, next_values

logger = logging.getLogger("nitra.audit")
UNITS = {"DO": "mg/L", "PH": None, "TEMPERATURE": "°C"}


def lock_state(db: Session) -> SimulationState:
    if not hosted_enabled():
        raise ValueError("Hosted demonstration is disabled")
    validate_hosted_config()
    # FOR NO KEY UPDATE serializes publishers without blocking unrelated FK inserts.
    pond = db.scalar(select(Pond).where(Pond.id == DEMO_POND_ID).with_for_update(key_share=True))
    state = db.get(SimulationState, DEMO_POND_ID)
    if pond is None or not pond.is_active or pond.name != DEMO_POND_NAME or state is None:
        raise ValueError("Hosted P001 has not been initialized")
    aerators = db.scalars(select(Aerator).where(Aerator.pond_id == DEMO_POND_ID)).all()
    if (len(aerators) != 1 or not demo_aerator.safe_demo_aerator(aerators[0])
            or aerators[0].name not in {demo_aerator.ORIGINAL_NAME, demo_aerator.SIMULATED_NAME}):
        raise ValueError("Hosted simulation requires the reserved unconnected software aerator")
    if db.scalar(select(Reading.id).where(
        Reading.pond_id == DEMO_POND_ID,
        (Reading.source_type != "simulation") | Reading.source_identifier.is_distinct_from(DEMO_SOURCE_ID)
        | Reading.device_id.is_not(None),
    ).limit(1)) is not None:
        raise ValueError("Hosted P001 has incompatible source history")
    return state


def payload_at(stamp: datetime, values: dict[str, Decimal]) -> ReadingCreate:
    return ReadingCreate.model_validate({
        "sourceType": "simulation", "sourceIdentifier": DEMO_SOURCE_ID,
        "recordedAt": stamp.isoformat(), "measurements": [
            {"parameterCode": code, "value": values[code], "unit": unit}
            for code, unit in UNITS.items()
        ],
    })


def latest_values(db: Session) -> tuple[Reading, dict[str, Decimal]]:
    reading = db.scalar(select(Reading).where(Reading.pond_id == DEMO_POND_ID)
                        .order_by(Reading.recorded_at.desc(), Reading.received_at.desc(), Reading.id.desc()).limit(1))
    if reading is None or reading.validation_status != "valid":
        raise ValueError("Latest hosted reading is missing or invalid")
    rows = db.execute(select(Measurement, MeasurementEvidence)
                      .outerjoin(MeasurementEvidence, MeasurementEvidence.measurement_id == Measurement.id)
                      .where(Measurement.reading_id == reading.id)).all()
    if len(rows) != len(UNITS) or {item.parameter_code for item, _ in rows} != set(UNITS):
        raise ValueError("Hosted history requires a complete synthetic reading")
    values = {}
    for item, evidence in rows:
        if (item.validation_status != "valid" or item.unit != UNITS[item.parameter_code]
                or evidence is None or evidence.quality_status != "simulated"
                or evidence.record_kind != "direct_input" or evidence.quality_signals != ["simulated_source"]
                or evidence.declared_unit_token != item.unit or not item.value.is_finite()
                or not 0 <= item.value <= (14 if item.parameter_code == "PH" else 40)):
            raise ValueError("Latest reading has incompatible synthetic provenance")
        values[item.parameter_code] = item.value
    return reading, values


def status(db: Session, state: SimulationState) -> dict:
    reading, values = latest_values(db)
    return {"pondId": DEMO_POND_ID, "mode": state.mode, "paused": state.paused,
            "changedAt": _utc(state.changed_at).isoformat(), "latestReadingId": reading.id,
            "latestRecordedAt": _utc(reading.recorded_at).isoformat(),
            "values": {code: float(value) for code, value in values.items()}}


def change_scenario(db: Session, state: SimulationState, actor_id: str, *, mode: str | None,
                    paused: bool | None) -> dict:
    if mode is not None and mode not in MODES:
        raise ValueError("Unknown hosted scenario")
    new_mode = state.mode if mode is None else mode
    new_paused = state.paused if paused is None else paused
    if (state.mode, state.paused) != (new_mode, new_paused):
        now = datetime.now(timezone.utc)
        if state.paused and not new_paused:
            state.resume_pending = True
        # A mode change during a pending resume must not move the resume boundary.
        # It may delay the first post-pause reading, never backfill paused time.
        if new_mode == "automatic" and state.mode != "automatic":
            state.cycle_step = 0
        state.mode = new_mode
        state.paused = new_paused
        state.changed_at = now
        state.changed_by_id = actor_id
        db.flush()
        logger.info("hosted_scenario actor=%s mode=%s paused=%s", actor_id, new_mode, new_paused)
    return status(db, state)


def publish_forecasts(db: Session, reading: Reading) -> tuple[int, list[str]]:
    origin = _utc(reading.recorded_at)
    if not origin <= datetime.now(timezone.utc) <= origin + timedelta(seconds=60):
        return 0, []
    published, unavailable = 0, []
    for code in CODES:
        try:
            # Independent savepoints let an unavailable auxiliary model leave telemetry and DO intact.
            with db.begin_nested():
                forest = load_forest(code)
                version = f"{forest['modelVersion']}-{forest['artifactSha256'][:12]}"
                if db.scalar(select(Prediction.id).where(
                    Prediction.pond_id == DEMO_POND_ID, Prediction.parameter_code == code,
                    Prediction.source_reading_id == reading.id, Prediction.model_version == version,
                ).limit(1)) is not None:
                    continue
                now = datetime.now(timezone.utc)
                inputs = history(db, now, DEMO_POND_ID, code)
                if inputs["readings"][-1]["readingId"] != reading.id:
                    raise ValueError("Forecast origin changed")
                value = forecast_value(forest, [row["value"] for row in inputs["readings"]], code)
                record_prediction(db, pond_id=DEMO_POND_ID, parameter_code=ParameterCode(code),
                                  predicted_value=Decimal(str(value)), generated_at=now,
                                  target_at=origin + timedelta(hours=1), horizon_minutes=60,
                                  model_version=version, source_reading_id=reading.id)
            published += 1
        except ValueError:
            unavailable.append(code)
    return published, unavailable


def advance(db: Session) -> dict:
    state = lock_state(db)
    reading, values = latest_values(db)
    now = datetime.now(timezone.utc)
    stamps = [] if state.paused else due_times(_utc(reading.recorded_at), now,
                                               resume_pending=state.resume_pending,
                                               changed_at=_utc(state.changed_at))
    if stamps:
        # Do not apply a newly chosen scenario retroactively to elapsed slots.
        for index, stamp in enumerate(stamps):
            mode = state.mode if stamp >= _utc(state.changed_at) else "hold"
            values = next_values(values, mode, state.cycle_step, stamp)
            if mode == "automatic":
                state.cycle_step = (state.cycle_step + 1) % CYCLE_LENGTH
            reading = save_reading(db, DEMO_POND_ID, payload_at(stamp, values), commit=False,
                                   evaluate_alerts=index == len(stamps)-1)
            if reading.validation_status != "valid":
                raise ValueError("Generated synthetic reading failed validation")
        state.resume_pending = False
        db.flush()
    predictions, unavailable = (0, []) if state.paused else publish_forecasts(db, reading)
    # Commands are independent of telemetry and only advance if already authorized.
    pending = db.scalar(select(AeratorCommand.id).where(
        AeratorCommand.pond_id == DEMO_POND_ID,
        AeratorCommand.aerator_id == demo_aerator.AERATOR_ID,
        AeratorCommand.command_status.in_(PENDING_STATUSES),
    ).limit(1))
    command = demo_aerator.tick(db, confirmed=True, hosted=True) if pending else {"status": "idle"}
    until_next = max(1000, int((_utc(reading.recorded_at) + INTERVAL - datetime.now(timezone.utc)).total_seconds() * 1000))
    next_poll = 5000 if command["status"] == "dispatched" else 30000 if state.paused else min(30000, until_next)
    # A delayed request can miss a publication window. Do not fabricate inference timestamps.
    return {"readingsAdded": len(stamps), "predictionsAdded": predictions,
            "forecastUnavailable": unavailable, "commandChanged": command["status"] != "idle",
            "commandStatus": command["status"], "nextPollMs": next_poll,
            "paused": state.paused, "latestRecordedAt": _utc(reading.recorded_at).isoformat()}


def advance_hybrid_do(db: Session) -> dict:
    result = {"readingsAdded": 0, "predictionsAdded": 0, "commandChanged": False, "nextPollMs": 300000}
    if not hybrid_do_enabled():
        return result
    validate_hosted_config()
    pond = db.scalar(select(Pond).where(Pond.id == POND_ID).with_for_update(key_share=True))
    device = db.get(Device, DEVICE_ID)
    if (db.get(SimulationState, DEMO_POND_ID) is None or pond is None or not pond.is_active
            or pond.name != POND_NAME or device is None or not device.is_active or device.pond_id != POND_ID
            or db.scalar(select(Aerator.id).where(Aerator.pond_id == POND_ID).limit(1)) is not None):
        raise ValueError("Hybrid synthetic DO requires the registered independent demonstration pond")
    now = datetime.now(timezone.utc)
    latest = db.scalar(select(Reading).join(Measurement).where(
        Reading.pond_id == POND_ID, Measurement.parameter_code == "DO",
    ).order_by(Reading.recorded_at.desc(), Reading.received_at.desc(), Reading.id.desc()).limit(1))
    if latest is not None:
        if latest.source_type != "simulation" or latest.source_identifier != DO_SOURCE_ID or latest.device_id is not None:
            raise ValueError("Hybrid DO source is incompatible")
        remaining = (_utc(latest.recorded_at) + INTERVAL - now).total_seconds()
        if remaining > 0:
            return {**result, "nextPollMs": max(1000, int(remaining * 1000))}
    # Independent illustrative DO, not inferred from the physical pH or temperature.
    phase = 2 * math.pi * (now.timestamp() % 86400) / 86400
    value = Decimal(f"{6.0 + 0.3 * math.sin(phase):.3f}")
    payload = ReadingCreate.model_validate({"sourceType": "simulation", "sourceIdentifier": DO_SOURCE_ID,
                                            "recordedAt": now.isoformat(), "measurements": [
                                                {"parameterCode": "DO", "unit": "mg/L", "value": value}]})
    save_reading(db, POND_ID, payload, commit=False)
    return {**result, "readingsAdded": 1}
