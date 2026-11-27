"""Prepare an explicitly named clean prototype database, without deleting records."""

import argparse
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import database_url, hosted_enabled, validate_hosted_config
from app.core.hybrid import DEMO_POND_ID, DEMO_POND_NAME, DEMO_SOURCE_ID, POND_ID
from app.db import get_sessionmaker
from app.models import (
    AeratorCommand,
    Measurement,
    Pond,
    PondContext,
    Prediction,
    Reading,
    SimulationState,
    Threshold,
    TreatmentAction,
)
from app.scripts.seed_demo import seed_demo
from app.scripts.seed_demo_history import DEFAULT_THRESHOLDS
from app.scripts.seed_hybrid import seed_hybrid
from app.services.measurement_evidence import make_measurement_evidence
from app.services.monitoring import PLAUSIBLE_RANGES, save_reading
from app.services.simulation import lock_state, payload_at
from app.services.synthetic_telemetry import CYCLE_LENGTH, HISTORY_LENGTH, INTERVAL, next_values


def seed_initial_history(db: Session, now: datetime) -> int:
    """Bulk-flush validated historical synthetic rows and evaluate only the current origin."""
    values = {"DO": Decimal("6.2"), "PH": Decimal("7.65"), "TEMPERATURE": Decimal("28")}
    # Use the same trajectory engine as subsequent live execution.
    records, measurements, submitted = [], [], []
    for i in range(HISTORY_LENGTH):
        stamp = now - INTERVAL * (HISTORY_LENGTH - 1 - i)
        values = next_values(values, "automatic", (i-HISTORY_LENGTH) % CYCLE_LENGTH, stamp)
        payload = payload_at(stamp, values)
        if i == HISTORY_LENGTH - 1:
            final = payload
            break
        rid = str(uuid4())
        records.append(Reading(id=rid, pond_id=DEMO_POND_ID, source_type="simulation",
                               source_identifier=DEMO_SOURCE_ID, recorded_at=stamp, validation_status="valid"))
        for item in payload.measurements:
            lo, hi = PLAUSIBLE_RANGES[item.parameter_code]
            if not lo <= item.value <= hi:
                raise ValueError("Historical synthetic measurement outside engineering range")
            measurements.append(Measurement(reading_id=rid, parameter_code=item.parameter_code.value,
                                            value=item.value, unit=item.unit, validation_status="valid"))
            submitted.append((item, payload))
    db.add_all(records)
    db.flush()
    db.add_all(measurements)
    db.flush()
    db.add_all([make_measurement_evidence(measurement, item, payload)
                for measurement, (item, payload) in zip(measurements, submitted, strict=True)])
    db.flush()
    # This ordinary ingestion path evaluates the latest state against configured thresholds.
    save_reading(db, DEMO_POND_ID, final, commit=False)
    return HISTORY_LENGTH


def initialize(db: Session) -> dict:
    if not hosted_enabled():
        raise ValueError("Enable explicit hosted demonstration configuration first")
    validate_hosted_config()
    name = db.execute(text("SELECT current_database()")).scalar_one()
    if name != make_url(database_url()).database:
        raise ValueError("Connected database does not match the configured demonstration target")
    if db.get(SimulationState, DEMO_POND_ID) is not None:
        lock_state(db)
        return {"status": "already_initialized", "readingsAdded": 0, "database": name}
    # A different database or legacy history is not silently repurposed or cleared.
    for model in (Reading, Prediction, TreatmentAction, AeratorCommand):
        if db.scalar(select(model.id).limit(1)) is not None:
            raise ValueError("Existing records found. Use a clean demonstration database")
    ponds = db.scalars(select(Pond)).all()
    if any(pond.id not in {DEMO_POND_ID, POND_ID} for pond in ponds):
        raise ValueError("Existing non-demonstration ponds found")
    if any(pond.id == DEMO_POND_ID and (pond.name != DEMO_POND_NAME or not pond.is_active) for pond in ponds):
        raise ValueError("Existing P001 conflicts with demonstration registration")
    seed_demo(db)
    seed_hybrid(db)
    db.scalar(select(Pond).where(Pond.id == DEMO_POND_ID).with_for_update(key_share=True))
    if db.get(SimulationState, DEMO_POND_ID) is not None:
        return {"status": "already_initialized", "readingsAdded": 0, "database": name}
    now = datetime.now(timezone.utc).replace(microsecond=0)
    for pond_id in (DEMO_POND_ID, POND_ID):
        existing = set(db.scalars(select(Threshold.parameter_code).where(Threshold.pond_id == pond_id)))
        for code, minimum, maximum, unit in DEFAULT_THRESHOLDS:
            if code not in existing:
                db.add(Threshold(pond_id=pond_id, parameter_code=code, unit=unit,
                                 min_value=Decimal(minimum), max_value=Decimal(maximum) if maximum else None))
        if db.get(PondContext, pond_id) is None:
            db.add(PondContext(pond_id=pond_id, culture_stage="Grow-out", stocking_date=now.date()-timedelta(days=41),
                               feeding_frequency_per_day=3, estimated_biomass_kg=Decimal("850"),
                               last_feeding_at=now-timedelta(hours=2)))
    db.add(SimulationState(pond_id=DEMO_POND_ID, mode="automatic", paused=False,
                           resume_pending=False, cycle_step=0, changed_at=now))
    db.flush()
    count = seed_initial_history(db, now)
    lock_state(db)
    db.commit()
    return {"status": "initialized", "database": name, "readingsAdded": count, "measurementsAdded": count*3}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-clean-demo-database", action="store_true")
    args = parser.parse_args()
    if not args.confirm_clean_demo_database:
        parser.error("Explicit clean demonstration database confirmation is required")
    with get_sessionmaker()() as db:
        try:
            result = initialize(db)
        except ValueError as exc:
            db.rollback()
            parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
