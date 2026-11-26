from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.core.hybrid import DEMO_POND_ID, POND_ID
from app.db import Base
from app.models import Alert, Measurement, Pond, Reading, Threshold
from app.services import alerts
from app.services.monitoring import get_latest_readings


@pytest.fixture
def query_db(monkeypatch):
    monkeypatch.setenv("NITRA_READING_MAX_AGE_MINUTES", "60")
    engine = create_engine("sqlite+pysqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all(Pond(id=pid, name=pid) for pid in ("P002", "P003", DEMO_POND_ID, POND_ID))
        db.commit()
    statements = []

    @event.listens_for(engine, "before_cursor_execute")
    def count_selects(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    yield engine, statements
    engine.dispose()


def add_reading(db, pond_id, code, value, at, *, status="valid", source="simulation"):
    row = Reading(
        pond_id=pond_id, source_type=source, source_identifier="QUERY-TEST",
        recorded_at=at, received_at=at, validation_status=status,
    )
    db.add(row)
    db.flush()
    db.add(Measurement(
        reading_id=row.id, parameter_code=code, value=Decimal(value),
        validation_status=status, unit="mg/L" if code == "DO" else None,
    ))
    db.flush()


def add_alert(db, pond_id, code="DO"):
    db.add(Alert(pond_id=pond_id, parameter_code=code, alert_type="actual",
                 status="active", severity="warning"))


def run(query_db, service, pond_id="P002"):
    engine, statements = query_db
    statements.clear()
    with Session(engine) as db:
        result = service(db, pond_id)
    return result, len(statements)


def test_latest_readings_join_preserves_order_and_missing_bounds(query_db):
    engine, _ = query_db
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        db.add_all([
            Threshold(pond_id="P002", parameter_code="DO", min_value=Decimal("4")),
            Threshold(pond_id="P002", parameter_code="TEMPERATURE", max_value=Decimal("30")),
            Threshold(pond_id="P003", parameter_code="PH", min_value=Decimal("9")),
        ])
        add_reading(db, "P002", "DO", "6", now)
        add_reading(db, "P002", "DO", "3", now)  # Measurement.id resolves timestamp ties.
        add_reading(db, "P003", "DO", "10", now + timedelta(seconds=1))
        add_reading(db, "P002", "PH", "7", now, source="manual")
        add_reading(db, "P002", "TEMPERATURE", "31", now)
        db.commit()
    response, count = run(query_db, get_latest_readings)
    rows = {r["parameterCode"].value: r for r in response["readings"]}
    assert count == 2
    assert rows["DO"]["value"] == 3 and rows["DO"]["parameterStatus"] == "warning"
    assert rows["PH"]["parameterStatus"] == "unavailable"
    assert rows["PH"]["sourceType"] == "manual"
    assert rows["TEMPERATURE"]["parameterStatus"] == "warning"
    assert rows["SALINITY"]["value"] is None


@pytest.mark.parametrize(
    ("value", "status", "age", "expected"),
    [
        ("3", "valid", 1, ["recheck", "evaluate_aeration"]),
        ("9", "valid", 1, ["recheck"]),
        ("5", "valid", 1, []),
        ("3", "invalid", 1, []),
        ("3", "valid", 90, []),
    ],
)
def test_recommendations_reuse_bounds(query_db, value, status, age, expected):
    engine, _ = query_db
    with Session(engine) as db:
        db.add(Threshold(pond_id="P002", parameter_code="DO",
                         min_value=Decimal("4"), max_value=Decimal("8")))
        add_reading(db, "P002", "DO", value,
                    datetime.now(timezone.utc) - timedelta(minutes=age), status=status)
        add_alert(db, "P002")
        db.commit()
    response, count = run(query_db, alerts.get_recommendations)
    assert count == 3
    assert [r["actionType"] for r in response["recommendations"]] == expected


def test_no_eligible_alert_skips_measurements_but_keeps_demo_path(query_db, monkeypatch):
    engine, _ = query_db
    with Session(engine) as db:
        add_alert(db, POND_ID)
        db.commit()
    for pond_id in ("P002", POND_ID):
        response, count = run(query_db, alerts.get_recommendations, pond_id)
        assert response == {"pondId": pond_id, "recommendations": []}
        assert count == 2
    called = []

    def demo_recommendations(db):
        called.append(True)
        return [{"actionType": "recheck"}]

    monkeypatch.setattr(alerts, "demo_recommendations", demo_recommendations)
    response, count = run(query_db, alerts.get_recommendations, DEMO_POND_ID)
    assert called == [True]
    assert response["recommendations"] == [{"actionType": "recheck"}]
    assert count == 2


@pytest.mark.parametrize("service", [get_latest_readings, alerts.get_recommendations])
def test_missing_pond_preserves_404(query_db, service):
    with pytest.raises(HTTPException) as exc:
        run(query_db, service, "MISSING")
    assert exc.value.status_code == 404
