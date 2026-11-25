"""Backend integration: internal-only evidence, with no API-contract changes."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_db
from app.db import Base
from app.main import app
from app.models import Measurement, MeasurementEvidence, Reading
from app.scripts.seed_demo import seed_demo

DEVICE_KEY = "test-ingest-key-only-not-for-production-12345"
OPERATOR_KEY = "test-operator-key-only-not-for-production-12345"
BASE = "/api/v1/ponds/P001/readings"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("NITRA_INGEST_API_KEY", DEVICE_KEY)
    monkeypatch.setenv("NITRA_OPERATOR_API_KEY", OPERATOR_KEY)
    monkeypatch.delenv("NITRA_IOT_API_KEYS_JSON", raising=False)
    monkeypatch.delenv("NITRA_SIMULATION_API_KEYS_JSON", raising=False)
    engine = create_engine(
        "sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    with Session(engine) as db:
        seed_demo(db)

    def override_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as http:
        yield http, engine
    app.dependency_overrides.clear()
    engine.dispose()


def payload(source="simulation", value=7.8):
    data = {
        "sourceType": source,
        "recordedAt": datetime.now(timezone(timedelta(hours=7))).isoformat(),
        "measurements": [{"parameterCode": "PH", "value": value, "unit": None}],
    }
    if source == "iot":
        data["deviceId"] = "SEN-001"
    else:
        data["sourceIdentifier"] = "SIM-LOCAL" if source == "simulation" else "MANUAL-01"
    return data


def ingest(http, body, headers=None):
    return http.post(BASE, json=body, headers=headers or {"X-Device-Key": DEVICE_KEY})


def load_evidence(engine, reading_id):
    with Session(engine) as db:
        row = db.execute(
            select(Reading, Measurement, MeasurementEvidence)
            .join(Measurement, Measurement.reading_id == Reading.id)
            .outerjoin(MeasurementEvidence, MeasurementEvidence.measurement_id == Measurement.id)
            .where(Reading.id == reading_id)
        ).one()
        return row


def test_existing_201_contract_unchanged_and_simulation_is_explicit(client):
    http, engine = client
    response = ingest(http, payload(value=7.875))
    assert response.status_code == 201, response.text
    assert set(response.json()) == {"readingId", "receivedAt", "validationStatus"}
    assert response.json()["validationStatus"] == "valid"
    reading, measurement, evidence = load_evidence(engine, response.json()["readingId"])
    assert reading.source_type == "simulation" and reading.source_identifier == "SIM-LOCAL"
    assert reading.device_id is None
    assert reading.received_at is not None
    assert measurement.value == Decimal("7.875")
    assert evidence.record_kind == "direct_input"
    assert evidence.input_decimal_text == "7.875"
    assert evidence.submitted_timestamp_with_offset.endswith("+07:00")
    assert evidence.quality_status == "simulated"
    assert evidence.quality_signals == ["simulated_source"]
    assert evidence.calibration_verification == "unverified"
    assert evidence.physical_unit_verification == "unverified"
    assert evidence.clock_verification == "unverified"
    assert evidence.sensor_provenance_verification == "unverified"


def test_existing_http_routes_and_response_schemas_are_not_expanded(client):
    http, _ = client
    paths = http.get("/openapi.json").json()["paths"]
    assert not any("/evidence" in path for path in paths)
    assert "/api/v1/ponds/{pondId}/readings" in paths
    assert "/api/v1/ponds/{pondId}/readings/latest" in paths
    reading = ingest(http, payload())
    assert reading.status_code == 201
    assert http.get(BASE, headers={"X-Operator-Key": OPERATOR_KEY}).status_code == 200
    assert http.get(BASE + "/latest", headers={"X-Operator-Key": OPERATOR_KEY}).status_code == 200
    assert http.get(BASE + f"/{reading.json()['readingId']}/evidence").status_code == 404


def test_iot_provenance_identifies_registered_device_without_claiming_calibration(client):
    http, engine = client
    response = ingest(http, payload(source="iot"))
    assert response.status_code == 201, response.text
    reading, measurement, evidence = load_evidence(engine, response.json()["readingId"])
    assert reading.source_type == "iot" and reading.device_id == "SEN-001"
    assert evidence.quality_status == "observed_unverified"
    assert evidence.quality_signals == []
    assert evidence.declared_unit_token is None
    assert evidence.calibration_verification == "unverified"


def test_manual_provenance_remains_separately_identified(client):
    http, engine = client
    response = ingest(http, payload(source="manual"), {"X-Operator-Key": OPERATOR_KEY})
    assert response.status_code == 201, response.text
    reading, _, evidence = load_evidence(engine, response.json()["readingId"])
    assert reading.source_type == "manual" and reading.source_identifier == "MANUAL-01"
    assert evidence.quality_status == "observed_unverified"


def test_invalid_is_retained_and_flagged_without_changing_original_validation(client):
    http, engine = client
    response = ingest(http, payload(value=18.0))
    assert response.status_code == 201, response.text
    assert response.json()["validationStatus"] == "invalid"
    reading, measurement, evidence = load_evidence(engine, response.json()["readingId"])
    assert measurement.value == Decimal("18.000")
    assert measurement.validation_reason == "outside_plausible_range"
    assert evidence.quality_status == "review_recommended"
    assert evidence.quality_signals == ["simulated_source", "outside_plausible_range"]
    assert reading.validation_status == "invalid"


def test_legacy_rows_are_not_backfilled_with_fictional_evidence(client):
    _, engine = client
    with Session(engine) as db:
        old = Reading(
            pond_id="P001", source_type="manual", source_identifier="OLD-SOURCE",
            recorded_at=datetime.now(timezone.utc),
        )
        db.add(old)
        db.flush()
        db.add(Measurement(reading_id=old.id, parameter_code="PH", value=Decimal("7.000")))
        db.commit()
        old_id = old.id
    reading, measurement, evidence = load_evidence(engine, old_id)
    assert reading.source_identifier == "OLD-SOURCE"
    assert measurement.value == Decimal("7.000")
    assert evidence is None


def test_cannot_inject_new_unverified_or_calibration_fields(client):
    http, _ = client
    data = payload()
    data["measurements"][0]["calibrationVerified"] = True
    assert ingest(http, data).status_code == 422
    data = payload()
    data["measurements"][0]["unit"] = "mg/L"
    assert ingest(http, data).status_code == 422


def test_multiple_measurements_get_distinct_sidecars(client):
    http, engine = client
    body = payload(value=7.125)
    body["measurements"].append({"parameterCode": "TEMPERATURE", "value": 29.125, "unit": "°C"})
    response = ingest(http, body)
    assert response.status_code == 201, response.text
    with Session(engine) as db:
        rows = db.execute(
            select(Measurement.parameter_code, Measurement.value, MeasurementEvidence)
            .join(MeasurementEvidence, MeasurementEvidence.measurement_id == Measurement.id)
            .where(Measurement.reading_id == response.json()["readingId"])
        ).all()
        assert len(rows) == 2
        assert {r.parameter_code: r.MeasurementEvidence.declared_unit_token for r in rows} == {
            "PH": None, "TEMPERATURE": "°C"
        }


def test_sidecars_rollback_atomically_with_measurements(client, monkeypatch):
    http, engine = client
    from app.services import alerts

    def fail(*args, **kwargs):
        raise RuntimeError("forced alert processing failure")

    monkeypatch.setattr(alerts, "process_actual_alerts", fail)
    with pytest.raises(RuntimeError, match="forced"):
        ingest(http, payload())
    with Session(engine) as db:
        assert db.scalar(select(MeasurementEvidence)) is None
        assert db.scalar(select(Measurement)) is None
