"""Populate the existing local demo pond with explicitly synthetic observations."""

import argparse
import json
import math
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import app_env
from app.core.hybrid import DEMO_POND_ID, DEMO_POND_NAME, DEMO_SOURCE_ID
from app.db import get_sessionmaker
from app.models import Aerator, Pond, PondContext, Reading, Threshold
from app.schemas.monitoring import ReadingCreate
from app.services.demo_forecast import history
from app.services.monitoring import _utc, save_reading

INTERVAL = timedelta(minutes=5)
HISTORY_LENGTH = 73  # Six hours including both endpoints.
DEFAULT_THRESHOLDS = (
    ("DO", "4", None, "mg/L"),
    ("PH", "7", "8.5", None),
    ("TEMPERATURE", "24", "32", "°C"),
)


def synthetic_values(index: int, scenario: str) -> dict[str, float]:
    """Illustrative history, not a biological simulator or sensor measurement."""
    if scenario not in {"declining", "low"} or not 0 <= index < HISTORY_LENGTH:
        raise ValueError("Invalid demonstration scenario or index")
    last = 4.8 if scenario == "declining" else 3.8
    remaining = HISTORY_LENGTH - 1 - index
    if remaining <= 11:
        do = last + remaining * 0.13
    else:
        do = last + 11 * 0.13 + 0.15 * math.sin((remaining - 11) / 6)
    return {
        "DO": round(do, 3),
        "PH": round(7.65 + 0.12 * math.sin(index / 8), 3),
        "TEMPERATURE": round(28 + 0.6 * math.sin(index / 10), 3),
    }


def seed_history(db: Session, *, scenario: str, confirmed: bool) -> dict:
    if app_env() != "development" or not confirmed:
        raise ValueError("Requires APP_ENV=development and explicit synthetic-data confirmation")
    # Keep this publisher isolated from the physical hybrid pond.
    pond = db.scalar(select(Pond).where(Pond.id == DEMO_POND_ID).with_for_update())
    if pond is None or not pond.is_active or pond.name != DEMO_POND_NAME:
        raise ValueError("Register the original P001 demo pond first with seed_demo")
    aerators = db.scalars(select(Aerator).where(Aerator.pond_id == pond.id)).all()
    if (len(aerators) != 1 or aerators[0].id != "AER-001"
            or aerators[0].connection_status not in {"unknown", "disconnected"}
            or aerators[0].confirmation_level != "unavailable"
            or aerators[0].physical_state_verified):
        raise ValueError("Seeding requires the unconnected demo aerator, not physical equipment")
    if db.scalar(select(Reading.id).where(
        Reading.pond_id == pond.id, Reading.source_type == "iot"
    ).limit(1)) is not None:
        raise ValueError("P001 contains physical-source history, use an isolated local demo database")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    latest = db.scalar(select(Reading).where(Reading.pond_id == pond.id)
                       .order_by(Reading.recorded_at.desc(), Reading.received_at.desc()).limit(1))
    last_at = _utc(latest.recorded_at) if latest else None
    if last_at is not None and last_at >= now - timedelta(seconds=60):
        # A repeated invocation must not generate new duplicate origins.
        try:
            current = history(db, datetime.now(timezone.utc), pond.id)
        except ValueError as exc:
            raise ValueError("Recent incompatible readings, wait for a clear history window") from exc
        origin = datetime.fromisoformat(current["readings"][-1]["recordedAt"])
        if origin != last_at or now - origin > timedelta(seconds=60):
            raise ValueError("Latest DO origin is not current, wait for a clear history window")
        return {"status": "already_seeded", "pondId": pond.id, "sourceIdentifier": DEMO_SOURCE_ID,
                "readingsAdded": 0, "latestReadingId": current["readings"][-1]["readingId"]}
    times = [now - INTERVAL * (HISTORY_LENGTH - 1 - i) for i in range(HISTORY_LENGTH)]
    pending = [(i, at) for i, at in enumerate(times) if last_at is None or at > last_at]
    if len(pending) < 12:
        raise ValueError("Recent history would overlap the required twelve-point window. Wait until more than 55 minutes after the latest reading or use an isolated local demo database")
    if scenario not in {"declining", "low"}:
        raise ValueError("Unknown demonstration scenario")
    existing_codes = set(db.scalars(select(Threshold.parameter_code).where(
        Threshold.pond_id == pond.id
    )).all())
    for code, minimum, maximum, unit in DEFAULT_THRESHOLDS:
        if code not in existing_codes:
            db.add(Threshold(pond_id=pond.id, parameter_code=code, unit=unit,
                             min_value=Decimal(minimum),
                             max_value=Decimal(maximum) if maximum else None))
    if db.get(PondContext, pond.id) is None:
        db.add(PondContext(pond_id=pond.id, culture_stage="Grow-out",
                           stocking_date=now.date() - timedelta(days=41),
                           feeding_frequency_per_day=3, estimated_biomass_kg=Decimal("850"),
                           last_feeding_at=now - timedelta(hours=2)))
    db.flush()
    latest_id = None
    for i, at in pending:
        values = synthetic_values(i, scenario)
        payload = ReadingCreate.model_validate({
            "sourceType": "simulation", "sourceIdentifier": DEMO_SOURCE_ID,
            "recordedAt": at.isoformat(),
            "measurements": [
                {"parameterCode": code, "value": values[code], "unit": unit}
                for code, _, _, unit in DEFAULT_THRESHOLDS
            ],
        })
        reading = save_reading(db, pond.id, payload, commit=False)
        if reading.validation_status != "valid":
            raise ValueError("Unexpected invalid generated reading")
        latest_id = reading.id
    return {"status": "seeded", "pondId": pond.id, "sourceIdentifier": DEMO_SOURCE_ID,
            "scenario": scenario, "readingsAdded": len(pending),
            "measurementsAdded": 3 * len(pending), "latestReadingId": latest_id,
            "latestRecordedAt": now.isoformat(), "scope": "synthetic_demonstration_only"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=("declining", "low"), default="declining")
    parser.add_argument("--confirm-synthetic", action="store_true")
    args = parser.parse_args()
    with get_sessionmaker()() as db:
        try:
            result = seed_history(db, scenario=args.scenario, confirmed=args.confirm_synthetic)
            db.commit()
        except ValueError as exc:
            db.rollback()
            parser.error(str(exc))
        except Exception:
            db.rollback()
            raise
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
