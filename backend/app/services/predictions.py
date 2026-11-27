import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.hybrid import DEMO_POND_ID, POND_ID
from app.models import Measurement, Pond, Prediction, Reading, Threshold
from app.schemas.monitoring import EXPECTED_UNITS, ParameterCode
from app.services.demo_forecast import (
    DEMO_SOURCES,
    current_demo_prediction,
    demo_version,
    demonstration_model,
    history,
)
from app.services.monitoring import MAX_FUTURE_SKEW, PLAUSIBLE_RANGES, _utc


def _setting(name: str, default: int, maximum: int) -> int:
    value = int(os.getenv(name, str(default)))
    if not 1 <= value <= maximum:
        raise ValueError(f"{name} must be between 1 and {maximum}")
    return value


def _require_timezone(value: datetime, name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must include a timezone offset")
    return value.astimezone(timezone.utc)


def record_prediction(
    db: Session,
    *,
    pond_id: str,
    parameter_code: ParameterCode,
    predicted_value: Decimal,
    generated_at: datetime,
    target_at: datetime,
    horizon_minutes: int,
    model_version: str,
    source_reading_id: str,
) -> Prediction:
    generated_at = _require_timezone(generated_at, "generated_at")
    target_at = _require_timezone(target_at, "target_at")
    if not 1 <= horizon_minutes <= 10080:
        raise ValueError("horizon_minutes must be between 1 and 10080")
    if abs((target_at - generated_at).total_seconds() - horizon_minutes * 60) > 60:
        raise ValueError("target_at must match horizon_minutes")
    if generated_at > datetime.now(timezone.utc) + MAX_FUTURE_SKEW:
        raise ValueError("generated_at must not be in the future")
    if not model_version.strip() or len(model_version) > 80:
        raise ValueError("model_version is required and must be at most 80 characters")
    minimum, maximum = PLAUSIBLE_RANGES[parameter_code]
    if not predicted_value.is_finite() or not minimum <= predicted_value <= maximum:
        raise ValueError("predicted_value is outside the plausible range")

    if db.get(Pond, pond_id) is None:
        raise ValueError("Pond not found")
    source = db.get(Reading, source_reading_id)
    if source is None or source.pond_id != pond_id:
        raise ValueError("source_reading_id does not belong to this pond")
    measurement = db.scalar(
        select(Measurement).where(
            Measurement.reading_id == source_reading_id,
            Measurement.parameter_code == parameter_code.value,
            Measurement.validation_status == "valid",
        )
    )
    if measurement is None:
        raise ValueError("source reading has no valid measurement for this parameter")
    max_input_age = _setting("NITRA_PREDICTION_INPUT_MAX_AGE_MINUTES", 60, 1440)
    recorded_at = _utc(source.recorded_at)
    if not generated_at - timedelta(minutes=max_input_age) <= recorded_at <= generated_at:
        raise ValueError("source measurement is stale or after prediction generation")

    if pond_id == POND_ID or demonstration_model(model_version):
        if (pond_id not in DEMO_SOURCES
                or not demo_version(model_version, parameter_code.value) or horizon_minutes != 60):
            raise ValueError("Invalid demonstration forecast scope")
        origin = history(db, datetime.now(timezone.utc), pond_id, parameter_code.value)["readings"][-1]
        origin_at = datetime.fromisoformat(origin["recordedAt"])
        if (origin["readingId"] != source_reading_id
                or not origin_at <= generated_at <= origin_at + timedelta(seconds=60)
                or target_at != origin_at + timedelta(hours=1)):
            raise ValueError("Demonstration forecast must match current history origin")

    threshold = db.scalar(
        select(Threshold).where(
            Threshold.pond_id == pond_id,
            Threshold.parameter_code == parameter_code.value,
        )
    )
    risk_status = "unavailable"
    if threshold is not None:
        outside = (
            (threshold.min_value is not None and predicted_value < threshold.min_value)
            or (threshold.max_value is not None and predicted_value > threshold.max_value)
        )
        risk_status = "warning" if outside else "normal"

    prediction = Prediction(
        pond_id=pond_id,
        parameter_code=parameter_code.value,
        predicted_value=predicted_value,
        generated_at=generated_at,
        target_at=target_at,
        horizon_minutes=horizon_minutes,
        model_version=model_version,
        source_reading_id=source_reading_id,
        risk_status=risk_status,
        min_value_snapshot=threshold.min_value if threshold is not None else None,
        max_value_snapshot=threshold.max_value if threshold is not None else None,
    )
    db.add(prediction)
    db.flush()
    if pond_id == DEMO_POND_ID and parameter_code is ParameterCode.DO and demo_version(model_version):
        from app.services.demo_predictive_alerts import sync_demo_predictive_alert

        sync_demo_predictive_alert(db)
    return prediction


def get_latest_predictions(
    db: Session, pond_id: str, parameter_code: ParameterCode | None
) -> dict:
    if db.get(Pond, pond_id) is None:
        raise HTTPException(status_code=404, detail="Pond not found")
    horizon = _setting("NITRA_PREDICTION_HORIZON_MINUTES", 60, 10080)
    max_age = _setting("NITRA_PREDICTION_MAX_AGE_MINUTES", 60, 10080)
    now = datetime.now(timezone.utc)
    codes = [parameter_code] if parameter_code is not None else list(ParameterCode)
    # Each scalar subquery keeps the existing indexed, deterministic top-one
    # lookup, but all parameters are retrieved in one database round trip.
    latest_ids = [
        select(Prediction.id)
        .where(Prediction.pond_id == pond_id, Prediction.parameter_code == code.value)
        .order_by(Prediction.generated_at.desc(), Prediction.created_at.desc(), Prediction.id.desc())
        .limit(1).correlate(None).scalar_subquery()
        for code in codes
    ]
    latest_by_code = {
        row.parameter_code: row
        for row in db.scalars(select(Prediction).where(Prediction.id.in_(latest_ids)))
    }
    thresholds = None
    result = []
    for code in codes:
        latest = latest_by_code.get(code.value)
        item = {
            "parameterCode": code,
            "predictedValue": None,
            "unit": EXPECTED_UNITS[code],
            "generatedAt": None,
            "targetAt": None,
            "horizonMinutes": horizon,
            "modelVersion": None,
            "predictionStatus": "unavailable",
            "riskStatus": "unavailable",
        }
        if latest is not None:
            item["horizonMinutes"] = latest.horizon_minutes
            item["modelVersion"] = latest.model_version
            generated_at = _utc(latest.generated_at)
            target_at = _utc(latest.target_at)
            usable = (
                generated_at <= now + MAX_FUTURE_SKEW
                and generated_at >= now - timedelta(minutes=max_age)
                and target_at > now
            )
            if pond_id == POND_ID or demonstration_model(latest.model_version):
                usable = usable and current_demo_prediction(db, latest, now)
            if usable:
                item["predictedValue"] = float(latest.predicted_value)
                item["generatedAt"] = generated_at
                item["targetAt"] = target_at
                item["predictionStatus"] = "valid"
                item["riskStatus"] = latest.risk_status
                if latest.risk_status != "unavailable":
                    if thresholds is None:
                        thresholds = {
                            row.parameter_code: row
                            for row in db.scalars(select(Threshold).where(
                                Threshold.pond_id == pond_id,
                                Threshold.parameter_code.in_([item.value for item in codes]),
                            ))
                        }
                    threshold = thresholds.get(code.value)
                    if (
                        threshold is None
                        or threshold.min_value != latest.min_value_snapshot
                        or threshold.max_value != latest.max_value_snapshot
                    ):
                        item["riskStatus"] = "unavailable"
        result.append(item)
    return {"pondId": pond_id, "predictions": result}
