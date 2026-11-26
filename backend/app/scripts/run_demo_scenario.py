"""Publish synthetic P001 telemetry and refresh the demonstration forecast."""

import argparse
import json
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.hybrid import DEMO_POND_ID, DEMO_SOURCE_ID
from app.db import get_sessionmaker
from app.models import Measurement, MeasurementEvidence, Pond, Reading
from app.schemas.monitoring import ReadingCreate
from app.scripts.run_demo_forecast import run_auxiliary, run_once
from app.scripts.seed_demo_history import DEFAULT_THRESHOLDS
from app.services.demo_forecast import INTERVAL, enabled, history
from app.services.monitoring import _utc, save_reading

MODES = ("hold", "decline", "recover")
MAX_CATCH_UP = 72
PUBLICATION_WINDOW = timedelta(seconds=50)


def next_values(values: dict[str, Decimal], mode: str) -> dict[str, Decimal]:
    """Illustrative changes, not a physical water-quality model."""
    if mode not in MODES:
        raise ValueError("Unknown synthetic scenario")
    do = values["DO"]
    if mode == "decline" and do > Decimal("2.8"):
        do = max(Decimal("2.8"), do - Decimal("0.3"))
    elif mode == "recover" and do < Decimal("6.2"):
        do = min(Decimal("6.2"), do + Decimal("0.4"))
    return {**values, "DO": do}


def advance(db: Session, *, mode: str, catch_up: bool = False, now: datetime | None = None) -> dict:
    """Append elapsed grid times within the caller's transaction."""
    if not enabled() or mode not in MODES:
        raise ValueError("Development demonstration forecasting and a valid scenario are required")
    actual_now = datetime.now(timezone.utc)
    now = actual_now if now is None else now
    if now.tzinfo is None or now.utcoffset() is None or now > actual_now:
        raise ValueError("Scenario clock must be timezone-aware and not in the future")
    db.scalar(select(Pond).where(Pond.id == DEMO_POND_ID).with_for_update())
    latest = db.scalar(select(Reading).where(Reading.pond_id == DEMO_POND_ID)
                       .order_by(Reading.recorded_at.desc(), Reading.received_at.desc()).limit(1))
    if latest is None:
        raise ValueError("Seed P001 history before starting the scenario")
    origin = _utc(latest.recorded_at)
    if origin > now:
        raise ValueError("Latest observation is in the future")
    # Check existing history at its origin, never bypass live prediction freshness.
    inputs = history(db, origin, DEMO_POND_ID)
    if inputs["readings"][-1]["readingId"] != latest.id:
        raise ValueError("Latest reading must be the complete synthetic demonstration reading")
    rows = db.execute(select(Measurement, MeasurementEvidence)
                      .outerjoin(MeasurementEvidence, MeasurementEvidence.measurement_id == Measurement.id)
                      .where(Measurement.reading_id == latest.id)).all()
    units = {code: unit for code, _, _, unit in DEFAULT_THRESHOLDS}
    if {item.parameter_code for item, _ in rows} != set(units) or len(rows) != len(units):
        raise ValueError("Latest synthetic reading must contain DO, pH and temperature")
    values = {}
    for item, evidence in rows:
        if (item.validation_status != "valid" or item.unit != units[item.parameter_code]
                or evidence is None or evidence.quality_status != "simulated"
                or evidence.record_kind != "direct_input" or evidence.quality_signals != ["simulated_source"]
                or evidence.declared_unit_token != item.unit or not item.value.is_finite()):
            raise ValueError("Latest reading has incompatible synthetic measurement provenance")
        values[item.parameter_code] = item.value
    due = (now - origin) // INTERVAL
    if due > MAX_CATCH_UP:
        raise ValueError("More than six hours of synthetic history are missing. Reseed an eligible history window")
    if due > 1 and not catch_up:
        raise ValueError("Multiple elapsed grid intervals. Use --catch-up to explicitly generate synthetic history")
    last_id = latest.id
    for offset in range(1, due + 1):
        # Earlier missed intervals hold the old value. Only the newest uses the chosen mode.
        values = next_values(values, mode if offset == due else "hold")
        stamp = origin + offset * INTERVAL
        payload = ReadingCreate.model_validate({
            "sourceType": "simulation", "sourceIdentifier": DEMO_SOURCE_ID,
            "recordedAt": stamp.isoformat(), "measurements": [
                {"parameterCode": code, "value": values[code], "unit": unit}
                for code, unit in units.items()
            ],
        })
        reading = save_reading(db, DEMO_POND_ID, payload, commit=False)
        if reading.validation_status != "valid":
            raise ValueError("Generated measurement failed validation")
        last_id = reading.id
    last_at = origin + due * INTERVAL
    return {"status": "advanced" if due else "waiting", "pondId": DEMO_POND_ID,
            "sourceIdentifier": DEMO_SOURCE_ID, "mode": mode, "readingsAdded": due,
            "latestReadingId": last_id, "latestRecordedAt": last_at.isoformat(),
            "nextRecordedAt": (last_at + INTERVAL).isoformat(),
            "values": {code: float(value) for code, value in values.items()},
            "scope": "synthetic_demonstration_only"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=MODES, default="hold")
    parser.add_argument("--model-dir", type=Path, default=Path("ai/artifacts/demo-do-model"))
    parser.add_argument("--aux-model-root", type=Path,
                        help="Optional root containing ph/ and temperature/ self-trained artifacts")
    parser.add_argument("--trusted-local-artifacts", action="store_true")
    parser.add_argument("--catch-up", action="store_true", help="Generate missed synthetic intervals explicitly")
    parser.add_argument("--watch", action="store_true", help="Continue on the existing five-minute grid")
    args = parser.parse_args()
    if not enabled() or not args.trusted_local_artifacts:
        parser.error("Enable development demonstration forecasting and use --trusted-local-artifacts")
    previous_id = None
    while True:
        with get_sessionmaker()() as db:
            try:
                result = advance(db, mode=args.mode, catch_up=args.catch_up)
                db.commit()
            except ValueError as exc:
                db.rollback()
                parser.error(str(exc))
        if previous_id != result["latestReadingId"]:
            print(json.dumps(result, allow_nan=False), flush=True)
            previous_id = result["latestReadingId"]
            origin = datetime.fromisoformat(result["latestRecordedAt"])
            if datetime.now(timezone.utc) - origin <= PUBLICATION_WINDOW:
                with get_sessionmaker()() as db:
                    try:
                        forecast = run_once(db, args.model_dir, trusted=True, pond_id=DEMO_POND_ID)
                        db.commit()
                    except ValueError as exc:
                        db.rollback()
                        forecast = {"status": "unavailable", "reason": str(exc), "writesPerformed": False}
                    print(json.dumps(forecast, allow_nan=False), flush=True)
                if args.aux_model_root is not None:
                    for forecast in run_auxiliary(args.aux_model_root):
                        print(json.dumps(forecast, allow_nan=False), flush=True)
            else:
                print(json.dumps({"status": "waiting_for_next_origin", "nextRecordedAt": result["nextRecordedAt"]}), flush=True)
        if not args.watch:
            return
        time.sleep(2)


if __name__ == "__main__":
    main()
