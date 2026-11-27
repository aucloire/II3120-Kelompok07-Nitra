"""Predictive warnings for the isolated synthetic P001 demonstration only."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.core.hybrid import DEMO_POND_ID
from app.models import Alert, Measurement, Prediction, Threshold
from app.services.demo_forecast import current_demo_prediction
from app.services.monitoring import _utc


def current_warning(db: Session, now: datetime) -> Prediction | None:
    """Use the same freshness and threshold requirements as the prediction API."""
    from app.services.predictions import _setting

    row = db.scalar(
        select(Prediction)
        .where(Prediction.pond_id == DEMO_POND_ID, Prediction.parameter_code == "DO")
        .order_by(Prediction.generated_at.desc(), Prediction.created_at.desc(), Prediction.id.desc())
        .limit(1)
    )
    if row is None or row.risk_status != "warning":
        return None
    max_age = timedelta(minutes=_setting("NITRA_PREDICTION_MAX_AGE_MINUTES", 60, 10080))
    if not now - max_age <= _utc(row.generated_at) <= now or _utc(row.target_at) <= now:
        return None
    if not current_demo_prediction(db, row, now):
        return None
    # Fetch the configured bounds and exact forecast source measurement together.
    # Both keys are unique; a missing row must still fail closed.
    pair = db.execute(
        select(Threshold, Measurement)
        .select_from(Threshold)
        .join(Measurement, and_(
            Measurement.reading_id == row.source_reading_id,
            Measurement.parameter_code == Threshold.parameter_code,
        ))
        .where(Threshold.pond_id == DEMO_POND_ID, Threshold.parameter_code == "DO")
    ).one_or_none()
    if pair is None:
        return None
    threshold, measured = pair
    if (threshold.min_value != row.min_value_snapshot
            or threshold.max_value != row.max_value_snapshot):
        return None
    # The predictive workflow is for early warning. Actual out-of-range DO is
    # handled by the existing actual alert and treatment evaluation services.
    if ((threshold.min_value is not None and measured.value < threshold.min_value)
            or (threshold.max_value is not None and measured.value > threshold.max_value)):
        return None
    if not ((threshold.min_value is not None and row.predicted_value < threshold.min_value)
            or (threshold.max_value is not None and row.predicted_value > threshold.max_value)):
        return None
    return row


def matches(alert: Alert, forecast: Prediction | None) -> bool:
    return bool(forecast is not None and alert.reading_id == forecast.source_reading_id
                and alert.target_at is not None and _utc(alert.target_at) == _utc(forecast.target_at)
                and alert.min_value_snapshot == forecast.min_value_snapshot
                and alert.max_value_snapshot == forecast.max_value_snapshot)


def _active_query():
    return select(Alert).where(
        Alert.pond_id == DEMO_POND_ID, Alert.parameter_code == "DO",
        Alert.alert_type == "predictive", Alert.status == "active",
    )


def sync_demo_predictive_alert(db: Session) -> bool:
    """Reconcile a warning with the current persisted forecast, without committing.

    The forecast publisher serializes writes using the existing pond lock.
    Each warning refers to one measurement origin and target time. A superseded
    warning remains in history. No actual measurement or action is fabricated.
    """
    now = datetime.now(timezone.utc)
    forecast = current_warning(db, now)
    alerts = db.scalars(_active_query().with_for_update()).all()
    retained = False
    changed = False
    for alert in alerts:
        if matches(alert, forecast) and not retained:
            retained = True
        else:
            alert.status = "resolved"
            alert.resolved_at = now
            alert.resolved_by_reading_id = None
            changed = True
    if forecast is not None and not retained:
        db.add(Alert(
            pond_id=DEMO_POND_ID, alert_type="predictive", parameter_code="DO",
            severity="warning", status="active", triggered_at=now,
            target_at=forecast.target_at, reading_id=forecast.source_reading_id,
            min_value_snapshot=forecast.min_value_snapshot,
            max_value_snapshot=forecast.max_value_snapshot,
        ))
        changed = True
    if changed:
        db.flush()
    return changed


def inactive_demo_alert_ids(db: Session) -> set[str]:
    """Project expired/superseded warnings as resolved, even with publisher stopped.

    This is a read-only view. Persisted resolution is reconciled by the publisher
    on its next successful inference. Resolution is not evidence of recovery.
    """
    alerts = db.scalars(_active_query()).all()
    if not alerts:
        return set()
    forecast = current_warning(db, datetime.now(timezone.utc))
    return {alert.id for alert in alerts if not matches(alert, forecast)}


def demo_recommendations(db: Session) -> list[dict]:
    alerts = db.scalars(_active_query()).all()
    if not alerts:
        return []
    forecast = current_warning(db, datetime.now(timezone.utc))
    if forecast is None:
        return []
    alert = next((a for a in alerts if matches(a, forecast)), None)
    if alert is None:
        return []
    items = [{
        "recommendationId": f"{alert.id}-recheck", "status": "available",
        "actionType": "recheck", "relatedAlertIds": [alert.id],
        "reason": "The synthetic DO model predicts a demonstration threshold violation.",
        "description": "Assign a demonstration field check and review the current reading.",
    }]
    if forecast.min_value_snapshot is not None and forecast.predicted_value < forecast.min_value_snapshot:
        items.append({
            "recommendationId": f"{alert.id}-aeration", "status": "available",
            "actionType": "evaluate_aeration", "relatedAlertIds": [alert.id],
            "reason": "Synthetic DO is forecast below the demonstration minimum.",
            "description": "Review the simulated aeration decision manually. No physical control is implied.",
        })
    return items
