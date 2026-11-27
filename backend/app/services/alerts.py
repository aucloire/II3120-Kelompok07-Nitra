import os
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.hybrid import DEMO_POND_ID, POND_ID
from app.models import Alert, Measurement, Pond, Reading, Threshold
from app.schemas.monitoring import ParameterCode
from app.services.demo_predictive_alerts import demo_recommendations, inactive_demo_alert_ids
from app.services.monitoring import (
    MAX_FUTURE_SKEW,
    _utc,
    latest_reading_snapshot,
    reading_max_age_minutes,
)


def process_actual_alerts(db: Session, reading: Reading, items: list[Measurement]) -> None:
    age_limit = int(os.getenv("NITRA_READING_MAX_AGE_MINUTES", "60"))
    if not 1 <= age_limit <= 1440:
        raise ValueError("NITRA_READING_MAX_AGE_MINUTES must be between 1 and 1440")

    now = datetime.now(timezone.utc)
    recorded_at = _utc(reading.recorded_at)
    if not now - timedelta(minutes=age_limit) <= recorded_at <= now + MAX_FUTURE_SKEW:
        return

    thresholds = {
        t.parameter_code: t
        for t in db.scalars(select(Threshold).where(Threshold.pond_id == reading.pond_id))
    }
    for item in items:
        if item.validation_status != "valid":
            continue
        previous = db.execute(
            select(Reading.recorded_at)
            .join(Measurement, Measurement.reading_id == Reading.id)
            .where(
                Reading.pond_id == reading.pond_id,
                Reading.id != reading.id,
                Measurement.parameter_code == item.parameter_code,
            )
            .order_by(Reading.recorded_at.desc(), Reading.received_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        if previous is not None and _utc(previous) > recorded_at:
            continue

        threshold = thresholds.get(item.parameter_code)
        if threshold is None:
            continue

        active = db.scalar(
            select(Alert)
            .where(
                Alert.pond_id == reading.pond_id,
                Alert.parameter_code == item.parameter_code,
                Alert.alert_type == "actual",
                Alert.status == "active",
            )
            .with_for_update()
        )
        outside = (
            (threshold.min_value is not None and item.value < threshold.min_value)
            or (threshold.max_value is not None and item.value > threshold.max_value)
        )
        if outside and active is None:
            db.add(
                Alert(
                    pond_id=reading.pond_id,
                    alert_type="actual",
                    parameter_code=item.parameter_code,
                    severity="warning",
                    status="active",
                    triggered_at=now,
                    reading_id=reading.id,
                    measurement_id=item.id,
                    observed_value=item.value,
                    min_value_snapshot=threshold.min_value,
                    max_value_snapshot=threshold.max_value,
                )
            )
        elif not outside and active is not None:
            active.status = "resolved"
            active.resolved_at = now
            active.resolved_by_reading_id = reading.id


def _require_pond(db: Session, pond_id: str) -> None:
    if db.get(Pond, pond_id) is None:
        raise HTTPException(status_code=404, detail="Pond not found")


def get_alerts(
    db: Session,
    pond_id: str,
    alert_type: str | None,
    status: str,
    parameter_code: ParameterCode | None,
    start: datetime | None,
    end: datetime | None,
    limit: int,
) -> dict:
    _require_pond(db, pond_id)
    query = (
        select(Alert, Reading.source_type, Reading.recorded_at)
        .outerjoin(Reading, Alert.reading_id == Reading.id)
        .where(Alert.pond_id == pond_id)
    )
    if alert_type:
        query = query.where(Alert.alert_type == alert_type)
    inactive = inactive_demo_alert_ids(db) if pond_id == DEMO_POND_ID else set()
    if status == "active":
        query = query.where(Alert.status == status, Alert.id.not_in(inactive))
    elif status == "resolved":
        query = query.where(or_(Alert.status == status, Alert.id.in_(inactive)))
    if parameter_code is not None:
        query = query.where(Alert.parameter_code == parameter_code.value)
    if start is not None:
        query = query.where(Alert.triggered_at >= _utc(start))
    if end is not None:
        query = query.where(Alert.triggered_at <= _utc(end))
    query = query.order_by(Alert.triggered_at.desc(), Alert.id.desc()).limit(limit)
    rows = db.execute(query).all()
    return {
        "pondId": pond_id,
        "alerts": [
            {
                "alertId": alert.id,
                "alertType": alert.alert_type,
                "parameterCode": alert.parameter_code,
                "severity": alert.severity,
                "triggeredAt": _utc(alert.triggered_at),
                "targetAt": _utc(alert.target_at) if alert.target_at else None,
                "status": "resolved" if alert.id in inactive else alert.status,
                "sourceReference": {
                    "type": "reading",
                    "readingId": alert.reading_id,
                    "parameterCode": alert.parameter_code,
                    "recordedAt": _utc(recorded_at) if recorded_at else None,
                    "sourceType": source_type,
                },
            }
            for alert, source_type, recorded_at in rows
        ],
    }


def get_recommendations(db: Session, pond_id: str) -> dict:
    _require_pond(db, pond_id)
    max_age_minutes = reading_max_age_minutes()
    alerts = list(
        db.scalars(
            select(Alert)
            .where(
                Alert.pond_id == pond_id,
                Alert.alert_type == "actual",
                Alert.status == "active",
            )
            .order_by(Alert.triggered_at.desc())
        )
    )
    # Hybrid synthetic DO is not eligible for operational recommendations.
    alerts = [alert for alert in alerts if not (pond_id == POND_ID and alert.parameter_code == "DO")]
    recommendations = []
    if alerts:
        readings, do_minimum = latest_reading_snapshot(db, pond_id, max_age_minutes)
        statuses = {row["parameterCode"].value: row for row in readings}
    else:
        statuses, do_minimum = {}, None
    for alert in alerts:
        if statuses[alert.parameter_code]["parameterStatus"] != "warning":
            continue
        recommendations.append(
            {
                "recommendationId": f"{alert.id}-recheck",
                "status": "available",
                "actionType": "recheck",
                "reason": f"Pengukuran aktual {alert.parameter_code} di luar batas evaluasi.",
                "relatedAlertIds": [alert.id],
                "description": f"Periksa ulang pengukuran {alert.parameter_code} sebelum mengambil tindakan.",
            }
        )
        if (
            alert.parameter_code == "DO"
            and do_minimum is not None
            and statuses["DO"]["value"] < float(do_minimum)
        ):
            recommendations.append(
                {
                    "recommendationId": f"{alert.id}-aeration",
                    "status": "available",
                    "actionType": "evaluate_aeration",
                    "reason": "Pengukuran aktual DO berada di bawah batas evaluasi.",
                    "relatedAlertIds": [alert.id],
                    "description": "Evaluasi kebutuhan aerasi secara manual sesuai kondisi kolam.",
                }
            )
    if pond_id == DEMO_POND_ID:
        recommendations.extend(demo_recommendations(db))
    return {"pondId": pond_id, "recommendations": recommendations}
