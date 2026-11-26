from datetime import datetime, timezone

from sqlalchemy import event, select
from test_demo_predictive_alerts import db as db
from test_demo_predictive_alerts import publish, seed

from app.models import Alert
from app.services import demo_predictive_alerts as service


def test_no_active_warning_skips_forecast_validation(db, monkeypatch):
    def unexpected(*args):
        raise AssertionError("Forecast validation is unnecessary without active alerts")

    monkeypatch.setattr(service, "current_warning", unexpected)
    assert service.demo_recommendations(db) == []


def test_warning_checks_threshold_and_measurement_together(db):
    forecast = publish(db, seed(db))
    db.commit()
    forecast_id = forecast.id
    statements = []
    engine = db.get_bind()

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement.lower())

    event.listen(engine, "before_cursor_execute", capture)
    try:
        warning = service.current_warning(db, datetime.now(timezone.utc))
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    assert warning is not None and warning.id == forecast_id
    threshold_queries = [sql for sql in statements if "from thresholds" in sql]
    assert len(threshold_queries) == 1
    assert "join measurements" in threshold_queries[0]
    assert not any("from measurements" in sql for sql in statements)
    assert {item["actionType"] for item in service.demo_recommendations(db)} == {
        "recheck", "evaluate_aeration",
    }


def test_no_active_warning_does_not_create_alert_on_read(db):
    publish(db, seed(db))
    db.commit()
    alert = db.scalar(select(Alert).where(Alert.alert_type == "predictive"))
    alert.status = "resolved"
    db.commit()
    assert service.demo_recommendations(db) == []
    assert db.scalar(select(Alert).where(Alert.status == "active")) is None
