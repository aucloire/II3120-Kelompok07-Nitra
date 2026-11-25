import os
import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_db
from app.core.security import hash_password
from app.db import Base
from app.main import app
from app.models import (
    ActionEvent,
    AeratorCommand,
    AeratorCommandEvent,
    Alert,
    AppUser,
    Measurement,
    Reading,
)
from app.scripts.run_acceptance import main as run_acceptance
from app.scripts.seed_demo import seed_demo

ROOT = "/api/v1"
MANAGER_PASSWORD = "AcceptanceManagerPassword123!"
OPERATOR_PASSWORD = "AcceptanceOperatorPassword123!"
SIM_KEY = "acceptance-simulator-secret-123456789"
IOT_KEY = "acceptance-device-secret-123456789"


@pytest.fixture
def workflow(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("NITRA_JWT_SECRET", "acceptance-only-jwt-secret-at-least-32-characters")
    monkeypatch.setenv("NITRA_READING_MAX_AGE_MINUTES", "60")
    monkeypatch.setenv("NITRA_SIMULATION_API_KEYS_JSON", f'{{"SIM-ACCEPTANCE":"{SIM_KEY}"}}')
    monkeypatch.setenv("NITRA_IOT_API_KEYS_JSON", f'{{"SEN-001":"{IOT_KEY}"}}')
    monkeypatch.setenv("NITRA_MANAGER_API_KEY", "acceptance-legacy-manager-key-12345")
    monkeypatch.setenv("NITRA_OPERATOR_API_KEY", "acceptance-legacy-operator-key-12345")
    monkeypatch.setenv("NITRA_INGEST_API_KEY", "acceptance-legacy-ingest-key-12345")

    db_url = os.environ.get("NITRA_ACCEPTANCE_DATABASE_URL")
    if db_url:
        parsed = make_url(db_url)
        name = parsed.database or ""
        if (
            parsed.get_backend_name() != "postgresql"
            or parsed.host != "db"
            or re.fullmatch(r"nitra_acceptance_[0-9a-f]{12}", name) is None
        ):
            pytest.fail("Refusing to run acceptance against a non-isolated database")
        engine = create_engine(db_url, pool_pre_ping=True)
        with engine.begin() as connection:
            connection.exec_driver_sql("TRUNCATE TABLE ponds, app_users RESTART IDENTITY CASCADE")
    else:
        engine = create_engine(
            "sqlite+pysqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, record):
            connection.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(engine)

    with Session(engine) as db:
        seed_demo(db)
        db.add_all(
            [
                AppUser(
                    username="acceptance-manager",
                    role="manager",
                    password_hash=hash_password(MANAGER_PASSWORD),
                ),
                AppUser(
                    username="acceptance-operator",
                    role="operator",
                    password_hash=hash_password(OPERATOR_PASSWORD),
                ),
            ]
        )
        db.commit()

    def override_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            yield client, engine
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def auth(client, role):
    password = MANAGER_PASSWORD if role == "manager" else OPERATOR_PASSWORD
    response = client.post(
        ROOT + "/auth/login",
        json={"username": f"acceptance-{role}", "password": password},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['accessToken']}"}


def patch_thresholds(client, manager, entries):
    response = client.patch(
        ROOT + "/ponds/P001/thresholds",
        headers=manager,
        json={"thresholds": entries},
    )
    assert response.status_code == 200, response.text
    return response.json()


def ingest(client, *, code, value, recorded_at=None, source="simulation"):
    timestamp = recorded_at or datetime.now(timezone.utc).isoformat()
    unit = {"DO": "mg/L", "PH": None, "TEMPERATURE": "°C", "SALINITY": "ppt"}[code]
    body = {
        "sourceType": source,
        "recordedAt": timestamp,
        "measurements": [{"parameterCode": code, "value": value, "unit": unit}],
    }
    if source == "iot":
        body["deviceId"] = "SEN-001"
    else:
        body["sourceIdentifier"] = "SIM-ACCEPTANCE"
    return client.post(
        ROOT + "/ponds/P001/readings",
        json=body,
        headers={"X-Device-Key": IOT_KEY if source == "iot" else SIM_KEY},
    )


def test_ac01_contract_and_role_access(workflow):
    http, _ = workflow
    manager = auth(http, "manager")
    operator = auth(http, "operator")
    assert http.get(ROOT + "/ponds").status_code == 401
    ponds = http.get(ROOT + "/ponds", headers=operator)
    assert ponds.status_code == 200
    assert ponds.json()["ponds"][0]["pondId"] == "P001"
    assert http.get(ROOT + "/auth/me", headers=manager).json()["role"] == "manager"
    assert http.get(ROOT + "/auth/me", headers=operator).json()["role"] == "operator"
    assert http.get(ROOT + "/ponds/NO-POND/readings/latest", headers=operator).status_code == 404
    assert http.patch(
        ROOT + "/ponds/P001/thresholds", headers=operator,
        json={"thresholds": [{"parameterCode": "DO", "minValue": 4}]},
    ).status_code == 403
    assert http.post(
        ROOT + "/ponds/P001/actions", headers=operator,
        json={"decisionType": "recheck_first"},
    ).status_code == 403


def test_ac02_actual_alert_and_recommendation_lifecycle(workflow):
    http, engine = workflow
    manager, operator = auth(http, "manager"), auth(http, "operator")
    patch_thresholds(http, manager, [
        {"parameterCode": "DO", "minValue": 4.0},
        {"parameterCode": "PH", "minValue": 7.0, "maxValue": 8.5},
    ])
    initial = http.get(ROOT + "/ponds/P001/readings/latest", headers=operator).json()
    assert all(row["parameterStatus"] == "unavailable" for row in initial["readings"])

    reading = ingest(http, code="DO", value=3.2)
    assert reading.status_code == 201, reading.text
    reading_id = reading.json()["readingId"]
    assert reading.json()["validationStatus"] == "valid"
    latest = http.get(ROOT + "/ponds/P001/readings/latest", headers=operator).json()
    actual = {row["parameterCode"]: row for row in latest["readings"]}
    assert actual["DO"]["parameterStatus"] == "warning"
    assert actual["DO"]["sourceType"] == "simulation"
    assert actual["SALINITY"]["parameterStatus"] == "unavailable"
    assert actual["SALINITY"]["value"] is None

    history = http.get(
        ROOT + "/ponds/P001/readings?parameterCode=DO&limit=10", headers=operator
    )
    assert history.status_code == 200
    assert any(row["readingId"] == reading_id for row in history.json()["readings"])
    active = http.get(ROOT + "/ponds/P001/alerts?status=active", headers=operator)
    assert active.status_code == 200
    assert len(active.json()["alerts"]) == 1
    assert active.json()["alerts"][0]["sourceReference"]["readingId"] == reading_id
    suggestions = http.get(ROOT + "/ponds/P001/recommendations", headers=operator).json()
    assert {rec["actionType"] for rec in suggestions["recommendations"]} == {
        "recheck", "evaluate_aeration"
    }
    with Session(engine) as db:
        assert db.scalars(select(AeratorCommand)).all() == []

    next_reading = ingest(http, code="DO", value=5.1)
    assert next_reading.status_code == 201, next_reading.text
    assert http.get(ROOT + "/ponds/P001/alerts?status=active", headers=operator).json()[
        "alerts"
    ] == []
    assert len(http.get(ROOT + "/ponds/P001/alerts?status=resolved", headers=operator).json()[
        "alerts"
    ]) == 1


def test_ac03_treatment_and_manual_aerator_command(workflow):
    http, engine = workflow
    manager, operator = auth(http, "manager"), auth(http, "operator")
    patch_thresholds(http, manager, [{"parameterCode": "DO", "minValue": 4.0}])
    before = ingest(http, code="DO", value=3.0, recorded_at=(
        datetime.now(timezone.utc) - timedelta(seconds=15)
    ).isoformat())
    assert before.status_code == 201, before.text
    alerts = http.get(ROOT + "/ponds/P001/alerts", headers=operator).json()["alerts"]
    assert len(alerts) == 1
    alert_id = alerts[0]["alertId"]
    operator_id = http.get(ROOT + "/auth/me", headers=operator).json()["userId"]
    task = http.post(
        ROOT + "/ponds/P001/actions", headers=manager,
        json={
            "decisionType": "recheck_first", "actionType": "recheck",
            "alertId": alert_id, "assigneeId": operator_id,
        },
    )
    assert task.status_code == 201, task.text
    action_id = task.json()["actionId"]
    assert task.json()["status"] == "assigned"
    progress = http.patch(
        ROOT + f"/ponds/P001/actions/{action_id}", headers=operator,
        json={"status": "in_progress"},
    )
    assert progress.status_code == 200

    base_path = ROOT + "/ponds/P001/aerators/AER-001"
    assert http.post(
        base_path + "/commands",
        json={"targetState": "on", "reason": "unauthenticated request"},
    ).status_code == 401
    command_body = {
        "targetState": "on",
        "reason": "Manual acceptance-test request",
        "relatedActionId": action_id,
    }
    command_headers = {**operator, "Idempotency-Key": "acceptance-aeration-command-1"}
    command = http.post(base_path + "/commands", headers=command_headers, json=command_body)
    assert command.status_code == 202, command.text
    command_id = command.json()["commandId"]
    assert command.json()["commandStatus"] == "queued"
    retry = http.post(base_path + "/commands", headers=command_headers, json=command_body)
    assert retry.status_code == 202 and retry.json()["commandId"] == command_id
    assert http.post(
        base_path + "/commands", headers=manager,
        json={"targetState": "off", "reason": "duplicate pending"},
    ).status_code == 409
    status = http.get(base_path + "/status", headers=operator).json()
    assert status["reportedState"] == "unknown"
    assert status["physicalStateVerified"] is False
    detail = http.get(base_path + f"/commands/{command_id}", headers=operator).json()
    assert detail["confirmationLevel"] == "unavailable"
    assert detail["actor"]["userId"] == operator_id
    assert detail["actor"]["role"] == "operator"
    assert http.patch(
        ROOT + f"/ponds/P001/actions/{action_id}", headers=operator,
        json={"status": "completed", "performedAt": datetime.now(timezone.utc).isoformat()},
    ).status_code == 409

    with Session(engine) as db:
        simulated_command = db.get(AeratorCommand, command_id)
        simulated_command.command_status = "executed"
        simulated_command.confirmation_level = "controller_reported"
        db.add(AeratorCommandEvent(command_id=command_id, status="executed", actor_role="controller"))
        db.commit()

    performed_at = datetime.now(timezone.utc).isoformat()
    recheck = ingest(http, code="DO", value=5.0)
    assert recheck.status_code == 201
    complete = http.patch(
        ROOT + f"/ponds/P001/actions/{action_id}", headers=operator,
        json={
            "status": "completed",
            "performedAt": performed_at,
            "recheckReadingId": recheck.json()["readingId"],
        },
    )
    assert complete.status_code == 200, complete.text
    assert complete.json()["evaluationStatus"] == "improved"
    actions = http.get(ROOT + "/ponds/P001/actions", headers=operator).json()["actions"]
    assert len(actions) == 1
    assert actions[0]["aeratorCommandId"] == command_id
    assert actions[0]["evaluationBeforeValue"] == 3.0
    assert actions[0]["evaluationAfterValue"] == 5.0
    assert [e["status"] for e in actions[0]["events"] if e["eventType"] == "created"] == [
        "assigned"
    ]
    with Session(engine) as db:
        assert len(db.scalars(select(AeratorCommand)).all()) == 1
        assert len(db.scalars(select(AeratorCommandEvent)).all()) == 2
        assert len(db.scalars(select(ActionEvent)).all()) >= 3


def test_ac04_invalid_and_stale_data_not_treated_as_safe(workflow):
    http, engine = workflow
    manager, operator = auth(http, "manager"), auth(http, "operator")
    patch_thresholds(http, manager, [{"parameterCode": "DO", "minValue": 4.0}])
    invalid = ingest(http, code="DO", value=55.0)
    assert invalid.status_code == 201
    assert invalid.json()["validationStatus"] == "invalid"
    latest = http.get(ROOT + "/ponds/P001/readings/latest", headers=operator).json()
    do_row = next(row for row in latest["readings"] if row["parameterCode"] == "DO")
    assert do_row["validationStatus"] == "invalid"
    assert do_row["parameterStatus"] == "unavailable"
    assert http.get(ROOT + "/ponds/P001/alerts", headers=operator).json()["alerts"] == []
    with Session(engine) as db:
        saved = db.scalar(select(Measurement).where(Measurement.parameter_code == "DO"))
        assert saved.validation_reason == "outside_plausible_range"

    stale = ingest(
        http, code="PH", value=7.8,
        recorded_at=(datetime.now(timezone.utc) - timedelta(hours=3)).isoformat(),
    )
    assert stale.status_code == 201
    ph = next(
        row for row in http.get(
            ROOT + "/ponds/P001/readings/latest", headers=operator
        ).json()["readings"] if row["parameterCode"] == "PH"
    )
    assert ph["freshnessStatus"] == "stale"
    assert ph["parameterStatus"] == "unavailable"
    with Session(engine) as db:
        assert len(db.scalars(select(Alert)).all()) == 0
        assert len(db.scalars(select(Reading)).all()) == 2


def test_ac05_prediction_unavailable_is_independent(workflow):
    http, _ = workflow
    operator = auth(http, "operator")
    response = http.get(ROOT + "/ponds/P001/predictions/latest", headers=operator)
    assert response.status_code == 200
    rows = response.json()["predictions"]
    assert {row["parameterCode"] for row in rows} == {
        "DO", "PH", "TEMPERATURE", "SALINITY"
    }
    assert all(
        row["predictedValue"] is None
        and row["predictionStatus"] == "unavailable"
        and row["riskStatus"] == "unavailable"
        for row in rows
    )
    selected = http.get(
        ROOT + "/ponds/P001/predictions/latest?parameterCode=SALINITY", headers=operator
    )
    assert selected.status_code == 200
    assert len(selected.json()["predictions"]) == 1
    assert selected.json()["predictions"][0]["predictionStatus"] == "unavailable"


def test_ac06_device_source_provenance_and_context(workflow):
    http, engine = workflow
    manager, operator = auth(http, "manager"), auth(http, "operator")
    report = http.patch(
        ROOT + "/ponds/P001/context", headers=manager,
        json={"cultureStage": "pembesaran", "estimatedBiomassKg": 120.0, "aeratorStatus": "on"},
    )
    assert report.status_code == 200, report.text
    assert report.json()["aeratorStatusSource"] == "manual_report"
    context = http.get(ROOT + "/ponds/P001/context", headers=operator)
    assert context.status_code == 200
    assert context.json()["aeratorStatus"] == "on"
    assert http.get(
        ROOT + "/ponds/P001/aerators/AER-001/status", headers=operator
    ).json()["reportedState"] == "unknown"
    assert ingest(http, code="TEMPERATURE", value=29.0).status_code == 201
    devices = http.get(ROOT + "/ponds/P001/devices/status", headers=operator).json()["devices"]
    assert devices[0]["dataFreshnessStatus"] == "missing"
    assert ingest(http, code="TEMPERATURE", value=29.1, source="iot").status_code == 201
    devices = http.get(ROOT + "/ponds/P001/devices/status", headers=operator).json()["devices"]
    assert devices[0]["dataFreshnessStatus"] == "fresh"
    assert devices[0]["connectionStatus"] == "unknown"
    with Session(engine) as db:
        readings = list(db.scalars(select(Reading)))
        assert {row.source_type for row in readings} == {"simulation", "iot"}


def test_ac07_exposed_routes_match_d2_contract(workflow):
    _, _ = workflow
    expected = {
        ("GET", "/api/v1/ponds"),
        ("POST", "/api/v1/ponds/{pondId}/readings"),
        ("GET", "/api/v1/ponds/{pondId}/readings/latest"),
        ("GET", "/api/v1/ponds/{pondId}/readings"),
        ("GET", "/api/v1/ponds/{pondId}/thresholds"),
        ("PATCH", "/api/v1/ponds/{pondId}/thresholds"),
        ("GET", "/api/v1/ponds/{pondId}/predictions/latest"),
        ("GET", "/api/v1/ponds/{pondId}/alerts"),
        ("GET", "/api/v1/ponds/{pondId}/recommendations"),
        ("POST", "/api/v1/ponds/{pondId}/actions"),
        ("PATCH", "/api/v1/ponds/{pondId}/actions/{actionId}"),
        ("GET", "/api/v1/ponds/{pondId}/actions"),
        ("GET", "/api/v1/ponds/{pondId}/devices/status"),
        ("GET", "/api/v1/ponds/{pondId}/context"),
        ("PATCH", "/api/v1/ponds/{pondId}/context"),
        ("POST", "/api/v1/ponds/{pondId}/aerators/{aeratorId}/commands"),
        ("GET", "/api/v1/ponds/{pondId}/aerators/{aeratorId}/status"),
        ("GET", "/api/v1/ponds/{pondId}/aerators/{aeratorId}/commands/{commandId}"),
    }
    response = workflow[0].get("/openapi.json")
    assert response.status_code == 200

    actual = {
        (method.upper(), path)
        for path, operations in response.json()["paths"].items()
        if path.startswith("/api/v1/ponds")
        for method in operations
        if method in {"get", "post", "patch"}
    }

    assert actual == expected


def test_ac08_acceptance_runner_rejects_unsafe_targets(monkeypatch, capsys):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql+psycopg://user:password@external-db:5432/nitra"
    )
    assert run_acceptance() == 2
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:password@db:5432/nitra")
    assert run_acceptance() == 2
    assert "Acceptance runner requires development" in capsys.readouterr().err
