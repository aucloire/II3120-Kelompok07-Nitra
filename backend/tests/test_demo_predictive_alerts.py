"""Predictive alert lifecycle without automatic aeration or fabricated measurements."""

import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.hybrid import DEMO_POND_ID, DEMO_POND_NAME, DEMO_SOURCE_ID, POND_ID
from app.db import Base
from app.models import Aerator, Alert, AppUser, Pond, Prediction, Reading, Threshold
from app.schemas.alerts import AlertList, RecommendationList
from app.schemas.monitoring import ParameterCode, ReadingCreate
from app.scripts.seed_demo_history import seed_history
from app.services.alerts import get_alerts, get_recommendations
from app.services.demo_predictive_alerts import sync_demo_predictive_alert
from app.services.monitoring import _utc, save_reading
from app.services.predictions import record_prediction

VERSION = "demo-do-random-forest-v1-0123456789ab"


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("NITRA_ENABLE_DEMO_FORECASTS", "1")
    engine = create_engine("sqlite+pysqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, autoflush=False) as session:
        session.add(Pond(id=DEMO_POND_ID, name=DEMO_POND_NAME))
        session.flush()
        session.add(Aerator(id="AER-001", pond_id=DEMO_POND_ID, name="Unconnected demo"))
        session.commit()
        yield session
    engine.dispose()


def seed(db, scenario="declining"):
    result = seed_history(db, scenario=scenario, confirmed=True)
    db.commit()
    return db.get(Reading, result["latestReadingId"])


def publish(db, reading, value="3.8", **overrides):
    now = datetime.now(timezone.utc)
    params = dict(pond_id=reading.pond_id, parameter_code=ParameterCode.DO,
                  predicted_value=Decimal(value), generated_at=now,
                  target_at=_utc(reading.recorded_at) + timedelta(hours=1),
                  horizon_minutes=60, model_version=VERSION, source_reading_id=reading.id)
    params.update(overrides)
    return record_prediction(db, **params)


def alerts(db, status="active", kind="predictive"):
    result = get_alerts(db, DEMO_POND_ID, kind, status, None, None, None, 50)
    return AlertList.model_validate(result).model_dump()["alerts"]


def recommendations(db):
    result = get_recommendations(db, DEMO_POND_ID)
    return RecommendationList.model_validate(result).model_dump()["recommendations"]


def test_early_warning_persists_and_links_source(db):
    reading = seed(db)
    prediction = publish(db, reading)
    db.commit()
    row, = alerts(db)
    assert row["alertType"] == "predictive"
    assert row["sourceReference"]["readingId"] == reading.id
    assert row["sourceReference"]["sourceType"].value == "simulation"
    assert row["targetAt"] == _utc(prediction.target_at)
    stored = db.get(Alert, row["alertId"])
    assert stored.observed_value is None
    assert stored.measurement_id is None
    assert {r["actionType"] for r in recommendations(db)} == {"recheck", "evaluate_aeration"}
    assert all(r["relatedAlertIds"] == [row["alertId"]] for r in recommendations(db))
    assert alerts(db, kind="actual") == []


def test_duplicate_sync_is_idempotent(db):
    publish(db, seed(db))
    db.commit()
    assert sync_demo_predictive_alert(db) is False
    assert len(db.scalars(select(Alert)).all()) == 1


def test_normal_prediction_resolves_previous_warning(db):
    reading = seed(db)
    publish(db, reading)
    db.commit()
    alert_id = alerts(db)[0]["alertId"]
    publish(db, reading, "5.2")
    db.commit()
    assert alerts(db) == []
    assert alerts(db, "resolved")[0]["alertId"] == alert_id
    assert db.get(Alert, alert_id).resolved_at is not None
    assert db.get(Alert, alert_id).resolved_by_reading_id is None
    assert recommendations(db) == []


def test_actual_low_reading_takes_precedence(db):
    reading = seed(db, "low")
    publish(db, reading, "3.1")
    db.commit()
    assert alerts(db) == []
    actual, = alerts(db, kind="actual")
    assert all(r["relatedAlertIds"] == [actual["alertId"]] for r in recommendations(db))
    assert recommendations(db)


def test_newer_invalid_input_hides_warning_read_only(db):
    reading = seed(db)
    publish(db, reading)
    db.commit()
    alert_id = alerts(db)[0]["alertId"]
    # A later invalid reading must not be treated as normal or keep an old warning current.
    payload = ReadingCreate.model_validate({
        "sourceType": "simulation", "sourceIdentifier": DEMO_SOURCE_ID,
        "recordedAt": (_utc(reading.recorded_at) + timedelta(seconds=1)).isoformat(),
        "measurements": [{"parameterCode": "DO", "value": 41, "unit": "mg/L"}],
    })
    save_reading(db, DEMO_POND_ID, payload)
    assert alerts(db) == []
    assert recommendations(db) == []
    assert alerts(db, "resolved")[0]["alertId"] == alert_id
    assert db.get(Alert, alert_id).status == "active"
    assert sync_demo_predictive_alert(db) is True
    db.commit()
    assert db.get(Alert, alert_id).status == "resolved"


def test_changed_threshold_removes_current_recommendation(db):
    publish(db, seed(db))
    db.commit()
    threshold = db.scalar(select(Threshold).where(Threshold.parameter_code == "DO"))
    threshold.min_value = Decimal("3")
    db.commit()
    assert alerts(db) == []
    assert recommendations(db) == []


def test_disabled_demo_hides_predictive_warning(db, monkeypatch):
    publish(db, seed(db))
    db.commit()
    monkeypatch.setenv("NITRA_ENABLE_DEMO_FORECASTS", "0")
    assert alerts(db) == []
    assert recommendations(db) == []


def test_prediction_and_alert_rollback_together(db):
    reading = seed(db)
    publish(db, reading)
    assert len(alerts(db)) == 1
    db.rollback()
    assert db.scalar(select(Prediction)) is None
    assert alerts(db, "all") == []


def test_other_pond_is_not_modified(db):
    db.add(Pond(id=POND_ID, name="Hybrid"))
    db.commit()
    publish(db, seed(db))
    db.commit()
    assert db.scalar(select(Alert).where(Alert.pond_id == POND_ID)) is None


def test_real_model_creates_warning(db):
    model_dir = os.getenv("NITRA_DEMO_TEST_MODEL_DIR")
    if not model_dir:
        pytest.skip("Requires the self-trained local demonstration artifact")
    from app.scripts.run_demo_forecast import run_once

    reading = seed(db)
    result = run_once(db, Path(model_dir), trusted=True, pond_id=DEMO_POND_ID)
    db.commit()
    assert result["sourceReadingId"] == reading.id
    assert result["predictedValue"] < 4.0
    alert, = alerts(db)
    assert alert["sourceReference"]["readingId"] == reading.id
    again = run_once(db, Path(model_dir), trusted=True, pond_id=DEMO_POND_ID)
    db.commit()
    assert again["status"] == "already_published" and again["writesPerformed"] is False
    assert len(alerts(db, "all")) == 1


def test_stale_forecast_is_not_an_active_warning(db, monkeypatch):
    publish(db, seed(db))
    db.commit()
    from app.services import demo_predictive_alerts

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(minutes=6)

    monkeypatch.setattr(demo_predictive_alerts, "datetime", Later)
    assert alerts(db) == []
    assert len(alerts(db, "resolved")) == 1
    assert recommendations(db) == []


def test_notification_uses_effective_warning_status(db, monkeypatch):
    user = AppUser(
        username="notification-test",
        role="operator",
        password_hash="unused-test-hash",
        created_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    db.add(user)
    db.commit()

    publish(db, seed(db))
    db.commit()
    from app.services.notifications import _alert_items

    alert_id = alerts(db)[0]["alertId"]
    item, = _alert_items(db, user, {alert_id})
    assert item["alertType"] == "predictive"
    assert item["alertStatus"] == "active"
    assert item["notificationId"] == f"alert:{alert_id}"

    monkeypatch.setenv("NITRA_ENABLE_DEMO_FORECASTS", "0")
    item, = _alert_items(db, user, {alert_id})
    assert item["alertStatus"] == "resolved"
    assert db.get(Alert, alert_id).status == "active"
