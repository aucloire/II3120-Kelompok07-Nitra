"""Compute and persist one synthetic DO forecast using trusted local artifacts."""

import argparse
import json
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.hybrid import POND_ID
from app.db import get_sessionmaker
from app.models import Pond, Prediction
from app.schemas.monitoring import ParameterCode
from app.services.demo_forecast import enabled, history
from app.services.predictions import record_prediction


def run_once(db: Session, model_dir: Path, *, trusted: bool) -> dict:
    if not enabled() or not trusted:
        raise ValueError("Enable development demonstration forecasting and trust only self-trained artifacts")
    from ai.demo.inference import predict

    # Serialize demonstration publishers on PostgreSQL, without locking ingestion globally.
    db.scalar(select(Pond).where(Pond.id == POND_ID).with_for_update())
    now = datetime.now(timezone.utc)
    inputs = history(db, now)
    forecast = predict(inputs, model_dir, trusted_local_artifacts=True, now=now)
    version = f"{forecast['modelVersion']}-{forecast['modelArtifactSha256'][:12]}"
    # Revalidate before publication in case a new reading arrived during inference.
    if history(db, datetime.now(timezone.utc)) != inputs:
        raise ValueError("DO history changed during inference, retry on next invocation")
    existing = db.scalar(select(Prediction).where(
        Prediction.pond_id == POND_ID, Prediction.parameter_code == "DO",
        Prediction.source_reading_id == forecast["sourceReadingId"],
        Prediction.model_version == version,
    ).limit(1))
    if existing is not None:
        return {**forecast, "status": "already_published", "predictionId": existing.id,
                "modelVersion": version, "writesPerformed": False}
    row = record_prediction(
        db, pond_id=POND_ID, parameter_code=ParameterCode.DO,
        predicted_value=Decimal(str(forecast["predictedValue"])),
        generated_at=datetime.fromisoformat(forecast["inferredAt"]),
        target_at=datetime.fromisoformat(forecast["targetAt"]),
        horizon_minutes=forecast["horizonMinutes"], model_version=version,
        source_reading_id=forecast["sourceReadingId"],
    )
    return {**forecast, "status": "published", "predictionId": row.id,
            "modelVersion": version, "writesPerformed": True}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=Path("ai/artifacts/demo-do-model"))
    parser.add_argument("--trusted-local-artifacts", action="store_true")
    parser.add_argument("--watch", action="store_true", help="Refresh every 10 seconds until stopped")
    args = parser.parse_args()
    if not enabled() or not args.trusted_local_artifacts:
        parser.error("Set NITRA_ENABLE_DEMO_FORECASTS=1 in development and use --trusted-local-artifacts")
    while True:
        with get_sessionmaker()() as db:
            try:
                result = run_once(db, args.model_dir, trusted=True)
                db.commit()
            except ValueError as exc:
                db.rollback()
                result = {"status": "unavailable", "reason": str(exc), "writesPerformed": False}
            print(json.dumps(result, allow_nan=False), flush=True)
        if not args.watch:
            return
        time.sleep(10)


if __name__ == "__main__":
    main()
