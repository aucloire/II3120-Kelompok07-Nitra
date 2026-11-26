"""Compute and persist one synthetic parameter forecast using trusted local artifacts."""

import argparse
import json
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.hybrid import DEMO_POND_ID, POND_ID
from app.db import get_sessionmaker
from app.models import Pond, Prediction
from app.schemas.monitoring import ParameterCode
from app.services.demo_forecast import DEMO_SOURCES, enabled, history
from app.services.predictions import record_prediction


def run_once(db: Session, model_dir: Path, *, trusted: bool, pond_id: str = POND_ID,
             parameter_code: ParameterCode = ParameterCode.DO) -> dict:
    if not enabled() or not trusted:
        raise ValueError("Enable development demonstration forecasting and trust only self-trained artifacts")
    if pond_id not in DEMO_SOURCES:
        raise ValueError("Invalid demonstration forecast scope")
    from ai.demo.inference import predict

    # Serialize demonstration publishers on PostgreSQL, without locking ingestion globally.
    db.scalar(select(Pond).where(Pond.id == pond_id).with_for_update())
    now = datetime.now(timezone.utc)
    inputs = history(db, now, pond_id, parameter_code.value)
    forecast = predict(inputs, model_dir, trusted_local_artifacts=True, now=now,
                       parameter_code=parameter_code.value)
    version = f"{forecast['modelVersion']}-{forecast['modelArtifactSha256'][:12]}"
    # Revalidate before publication in case a new reading arrived during inference.
    if history(db, datetime.now(timezone.utc), pond_id, parameter_code.value) != inputs:
        raise ValueError("Measurement history changed during inference, retry on next invocation")
    existing = db.scalar(select(Prediction).where(
        Prediction.pond_id == pond_id, Prediction.parameter_code == parameter_code.value,
        Prediction.source_reading_id == forecast["sourceReadingId"],
        Prediction.model_version == version,
    ).limit(1))
    if existing is not None:
        changed = False
        if pond_id == DEMO_POND_ID and parameter_code is ParameterCode.DO:
            from app.services.demo_predictive_alerts import sync_demo_predictive_alert

            changed = sync_demo_predictive_alert(db)
        return {**forecast, "status": "already_published", "predictionId": existing.id,
                "modelVersion": version, "writesPerformed": changed}
    row = record_prediction(
        db, pond_id=pond_id, parameter_code=parameter_code,
        predicted_value=Decimal(str(forecast["predictedValue"])),
        generated_at=datetime.fromisoformat(forecast["inferredAt"]),
        target_at=datetime.fromisoformat(forecast["targetAt"]),
        horizon_minutes=forecast["horizonMinutes"], model_version=version,
        source_reading_id=forecast["sourceReadingId"],
    )
    return {**forecast, "status": "published", "predictionId": row.id,
            "modelVersion": version, "writesPerformed": True}


def run_auxiliary(root: Path) -> list[dict]:
    """Use independent transactions so missing auxiliary artifacts cannot block DO."""
    results = []
    for code in (ParameterCode.PH, ParameterCode.TEMPERATURE):
        with get_sessionmaker()() as db:
            try:
                result = run_once(db, root / code.value.lower(), trusted=True,
                                  pond_id=DEMO_POND_ID, parameter_code=code)
                db.commit()
            except ValueError as exc:
                db.rollback()
                result = {"status": "unavailable", "parameterCode": code.value,
                          "reason": str(exc), "writesPerformed": False}
            results.append(result)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pond-id", choices=tuple(DEMO_SOURCES), default=POND_ID)
    parser.add_argument("--model-dir", type=Path, default=Path("ai/artifacts/demo-do-model"))
    parser.add_argument("--aux-model-root", type=Path,
                        help="Optional root containing ph/ and temperature/ self-trained artifacts")
    parser.add_argument("--trusted-local-artifacts", action="store_true")
    parser.add_argument("--seed-demo-history", choices=("declining", "low"),
                        help="Explicitly seed synthetic P001 history before inference")
    parser.add_argument("--watch", action="store_true", help="Refresh every 10 seconds until stopped")
    args = parser.parse_args()
    if not enabled() or not args.trusted_local_artifacts:
        parser.error("Set NITRA_ENABLE_DEMO_FORECASTS=1 in development and use --trusted-local-artifacts")
    if args.aux_model_root is not None and args.pond_id != DEMO_POND_ID:
        parser.error("Auxiliary forecasts are restricted to P001")
    if args.seed_demo_history:
        if args.pond_id != DEMO_POND_ID:
            parser.error("Synthetic three-parameter seeding is restricted to P001")
        from app.scripts.seed_demo_history import seed_history

        with get_sessionmaker()() as db:
            try:
                result = seed_history(db, scenario=args.seed_demo_history, confirmed=True)
                db.commit()
            except ValueError as exc:
                db.rollback()
                parser.error(str(exc))
            print(json.dumps(result, allow_nan=False), flush=True)
    while True:
        with get_sessionmaker()() as db:
            try:
                result = run_once(db, args.model_dir, trusted=True, pond_id=args.pond_id)
                db.commit()
            except ValueError as exc:
                db.rollback()
                result = {"status": "unavailable", "reason": str(exc), "writesPerformed": False}
            print(json.dumps(result, allow_nan=False), flush=True)
        if args.aux_model_root is not None:
            for forecast in run_auxiliary(args.aux_model_root):
                print(json.dumps(forecast, allow_nan=False), flush=True)
        if not args.watch:
            return
        time.sleep(10)


if __name__ == "__main__":
    main()
