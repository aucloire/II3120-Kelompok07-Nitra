from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_db
from app.core.config import cors_origins, validate_security_config
from app.core.security import hash_password
from app.db import Base
from app.main import app
from app.models import ActionEvent, AeratorCommandEvent, AppUser, Threshold
from app.scripts.seed_demo import seed_demo

ROOT = "/api/v1"
MANAGER_PASSWORD = "SecureManagerPassword123!"
OPERATOR_PASSWORD = "SecureOperatorPassword123!"


@pytest.fixture
def context(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("NITRA_JWT_SECRET", "unit-test-secret-not-for-production-123456789")
    monkeypatch.setenv("NITRA_MANAGER_API_KEY", "m3c-legacy-manager-key-12345678")
    monkeypatch.setenv("NITRA_OPERATOR_API_KEY", "m3c-legacy-operator-key-12345678")
    monkeypatch.setenv("NITRA_INGEST_API_KEY", "m3c-legacy-device-key-123456789")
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
        db.add_all([
            AppUser(
                username="admin", role="manager", password_hash=hash_password(MANAGER_PASSWORD)
            ),
            AppUser(
                username="petugas", role="operator", password_hash=hash_password(OPERATOR_PASSWORD)
            ),
        ])
        db.commit()

    def override_get_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, engine
    app.dependency_overrides.clear()
    engine.dispose()


def login(client, username="admin", password=MANAGER_PASSWORD):
    return client.post(ROOT + "/auth/login", json={"username": username, "password": password})


def manager(client):
    response = login(client)
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['accessToken']}"}


def operator(client):
    response = login(client, "petugas", OPERATOR_PASSWORD)
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['accessToken']}"}


def test_login_and_me_return_role_scoped_identity(context):
    http, _ = context
    response = login(http)
    assert response.status_code == 200, response.text
    assert response.json()["role"] == "manager"
    assert response.json()["tokenType"] == "bearer"
    assert response.json()["expiresIn"] == 3600
    assert response.headers["Cache-Control"] == "no-store"
    assert "password" not in response.text.lower()
    me = http.get(ROOT + "/auth/me", headers=manager(http))
    assert me.status_code == 200
    assert me.json()["username"] == "admin"
    assert me.json()["role"] == "manager"
    assert "passwordHash" not in me.text
    assert http.get(ROOT + "/auth/me").status_code == 401
    assert http.get(ROOT + "/auth/me", headers={"X-Manager-Key": "m3c-legacy-manager-key-12345678"}).status_code == 401


def test_invalid_password_and_missing_user_do_not_log_in(context):
    http, _ = context
    assert login(http, "admin", "wrong").status_code == 401
    assert login(http, "missing", MANAGER_PASSWORD).status_code == 401
    assert login(http, "admin", MANAGER_PASSWORD).status_code == 200


def test_operator_can_queue_aerator_but_cannot_modify_threshold(context):
    http, _ = context
    headers = operator(http)
    assert http.get(ROOT + "/ponds", headers=headers).status_code == 200
    response = http.patch(
        ROOT + "/ponds/P001/thresholds", headers=headers,
        json={"thresholds": [{"parameterCode": "DO", "minValue": 4}]},
    )
    assert response.status_code == 403
    command = http.post(
        ROOT + "/ponds/P001/aerators/AER-001/commands", headers=headers,
        json={"targetState": "on", "reason": "Operator requests aeration", "logDecision": True},
    )
    assert command.status_code == 202, command.text
    status = http.get(ROOT + "/ponds/P001/aerators/AER-001/status", headers=manager(http)).json()
    assert status["latestCommand"]["commandId"] == command.json()["commandId"]
    assert status["latestCommand"]["actor"]["username"] == "petugas"
    assert status["latestCommand"]["actor"]["role"] == "operator"
    assert status["latestCommand"]["relatedActionId"] is not None
    assert status["reportedState"] == "unknown"
    assert http.post(
        ROOT + "/ponds/P001/actions", headers=headers,
        json={"decisionType": "recheck_first", "actionType": "recheck"},
    ).status_code == 403


def test_manager_bearer_can_read_and_write_with_user_audit(context):
    http, engine = context
    headers = manager(http)
    assert http.get(ROOT + "/ponds", headers=headers).status_code == 200
    threshold = http.patch(
        ROOT + "/ponds/P001/thresholds", headers=headers,
        json={"thresholds": [{"parameterCode": "DO", "minValue": 4}]},
    )
    assert threshold.status_code == 200, threshold.text
    action = http.post(
        ROOT + "/ponds/P001/actions", headers=headers,
        json={"decisionType": "evaluate_aeration", "actionType": "aeration"},
    )
    assert action.status_code == 201, action.text
    command = http.post(
        ROOT + "/ponds/P001/aerators/AER-001/commands", headers=headers,
        json={"targetState": "on", "reason": "Manager requests check of aerator"},
    )
    assert command.status_code == 202, command.text
    with Session(engine) as db:
        admin = db.scalar(select(AppUser).where(AppUser.username == "admin"))
        assert threshold.json()["updatedBy"] == admin.id
        assert db.scalar(select(Threshold).where(Threshold.parameter_code == "DO")).updated_by_id == admin.id
        action_event = db.scalar(select(ActionEvent).where(ActionEvent.action_id == action.json()["actionId"]))
        assert action_event.actor_role == "manager"
        assert action_event.actor_user_id == admin.id
        aerator_event = db.scalar(select(AeratorCommandEvent))
        assert aerator_event.actor_role == "manager"
        assert aerator_event.actor_user_id == admin.id
    assert http.get(
        ROOT + "/ponds/P001/aerators/AER-001/status", headers=headers
    ).json()["physicalStateVerified"] is False


def test_operator_can_update_action_and_manual_reading_with_bearer(context):
    http, engine = context
    action = http.post(
        ROOT + "/ponds/P001/actions", headers=manager(http),
        json={"decisionType": "recheck_first", "actionType": "recheck"},
    )
    assert action.status_code == 201
    headers = operator(http)
    progress = http.patch(
        ROOT + f"/ponds/P001/actions/{action.json()['actionId']}", headers=headers,
        json={"status": "in_progress"},
    )
    assert progress.status_code == 200, progress.text
    reading = http.post(
        ROOT + "/ponds/P001/readings", headers=headers,
        json={
            "sourceType": "manual",
            "sourceIdentifier": "OPERATOR-001",
            "recordedAt": datetime.now(timezone.utc).isoformat(),
            "measurements": [{"parameterCode": "PH", "value": 7.6, "unit": None}],
        },
    )
    assert reading.status_code == 201, reading.text
    with Session(engine) as db:
        operator_user = db.scalar(select(AppUser).where(AppUser.username == "petugas"))
        events = list(db.scalars(select(ActionEvent).where(ActionEvent.action_id == action.json()["actionId"])))
        assert events[-1].actor_role == "operator"
        assert events[-1].actor_user_id == operator_user.id


def test_invalid_expired_forged_and_disabled_tokens_rejected(context):
    http, engine = context
    headers = manager(http)
    assert http.get(ROOT + "/ponds", headers={"Authorization": "Bearer bad"}).status_code == 401
    bad = jwt.encode({
        "sub": "x", "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        "aud": "nitra-api", "iss": "nitra", "jti": "id",
    }, "incorrect-key-with-at-least-32-characters", algorithm="HS256")
    assert http.get(ROOT + "/ponds", headers={"Authorization": "Bearer " + bad}).status_code == 401
    good_claims = jwt.decode(
        headers["Authorization"].split()[1],
        "unit-test-secret-not-for-production-123456789",
        algorithms=["HS256"], audience="nitra-api", issuer="nitra",
    )
    good_claims["exp"] = datetime.now(timezone.utc) - timedelta(minutes=1)
    expired = jwt.encode(good_claims, "unit-test-secret-not-for-production-123456789", algorithm="HS256")
    assert http.get(ROOT + "/ponds", headers={"Authorization": "Bearer " + expired}).status_code == 401
    assert http.get(
        ROOT + "/ponds", headers={"Authorization": "Bearer bad", "X-Operator-Key": "m3c-legacy-operator-key-12345678"}
    ).status_code == 401
    with Session(engine) as db:
        user = db.scalar(select(AppUser).where(AppUser.username == "admin"))
        user.is_active = False
        db.commit()
    assert http.get(ROOT + "/ponds", headers=headers).status_code == 401


def test_role_change_uses_database_not_stale_role_claim(context):
    http, engine = context
    headers = manager(http)
    with Session(engine) as db:
        user = db.scalar(select(AppUser).where(AppUser.username == "admin"))
        user.role = "operator"
        db.commit()
    result = http.post(
        ROOT + "/ponds/P001/aerators/AER-001/commands", headers=headers,
        json={"targetState": "on", "reason": "must be forbidden"},
    )
    assert result.status_code == 202
    assert http.patch(ROOT + "/ponds/P001/thresholds", headers=headers,
                      json={"thresholds": [{"parameterCode": "DO", "minValue": 4}]}).status_code == 403


def test_iot_key_bound_to_registered_device(context, monkeypatch):
    http, _ = context
    monkeypatch.setenv("NITRA_IOT_API_KEYS_JSON", '{"SEN-001":"one-device-only-secret-abcdef"}')
    payload = {
        "sourceType": "iot", "deviceId": "SEN-001",
        "recordedAt": datetime.now(timezone.utc).isoformat(),
        "measurements": [{"parameterCode": "TEMPERATURE", "value": 29, "unit": "°C"}],
    }
    path = ROOT + "/ponds/P001/readings"
    assert http.post(path, headers={"X-Device-Key": "m3c-legacy-device-key-123456789"}, json=payload).status_code == 401
    assert http.post(path, headers={"X-Device-Key": "one-device-only-secret-abcdef"}, json=payload).status_code == 201
    payload["deviceId"] = "SEN-FAKE"
    assert http.post(path, headers={"X-Device-Key": "one-device-only-secret-abcdef"}, json=payload).status_code == 401
    assert http.post(path, headers=manager(http), json=payload).status_code == 403


def test_legacy_keys_and_simulation_rejected_outside_development(context, monkeypatch):
    http, _ = context
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("NITRA_IOT_API_KEYS_JSON", '{"SEN-001":"strong-device-secret-123456789"}')
    assert http.get(ROOT + "/ponds", headers={"X-Operator-Key": "m3c-legacy-operator-key-12345678"}).status_code == 401
    assert http.get(ROOT + "/ponds", headers=manager(http)).status_code == 200
    reading = {
        "sourceType": "simulation", "sourceIdentifier": "SIM-LOCAL",
        "recordedAt": datetime.now(timezone.utc).isoformat(),
        "measurements": [{"parameterCode": "PH", "value": 7.5, "unit": None}],
    }
    assert http.post(ROOT + "/ponds/P001/readings", headers={"X-Device-Key": "m3c-legacy-device-key-123456789"}, json=reading).status_code == 403
    reading = {
        **reading, "sourceType": "iot", "deviceId": "SEN-001"
    }
    reading.pop("sourceIdentifier")
    assert http.post(ROOT + "/ponds/P001/readings", headers={"X-Device-Key": "strong-device-secret-123456789"}, json=reading).status_code == 201


def test_request_id_and_security_headers(context):
    http, _ = context
    response = http.get(ROOT + "/ponds", headers=operator(http))
    assert response.status_code == 200
    assert len(response.headers["X-Request-ID"]) == 32
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert http.get(ROOT + "/ponds", headers={"X-Operator-Key": "invalid"}).status_code == 401


def test_cors_config_rejects_wildcard_and_non_https_in_production(monkeypatch):
    monkeypatch.setenv("NITRA_CORS_ORIGINS", "*")
    with pytest.raises(ValueError):
        cors_origins()
    monkeypatch.setenv("NITRA_CORS_ORIGINS", "https://example.com/path")
    with pytest.raises(ValueError):
        cors_origins()
    monkeypatch.setenv("NITRA_CORS_ORIGINS", "http://localhost:5174")
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(ValueError):
        validate_security_config()
    monkeypatch.setenv("NITRA_CORS_ORIGINS", "https://dashboard.example.com")
    monkeypatch.delenv("NITRA_JWT_SECRET", raising=False)
    with pytest.raises(Exception):
        validate_security_config()
    monkeypatch.setenv("NITRA_JWT_SECRET", "strong-production-signing-secret-123456789")
    validate_security_config()


def test_openapi_preserves_18_business_endpoints_and_adds_auth(context):
    http, _ = context
    paths = http.get("/openapi.json").json()["paths"]
    assert ROOT + "/auth/login" in paths
    assert ROOT + "/auth/me" in paths
    assert ROOT + "/ponds/{pondId}/aerators/{aeratorId}/commands/{commandId}" in paths
    assert sum(
        len([method for method in entry if method in {"get", "post", "patch"}])
        for path, entry in paths.items() if path.startswith(ROOT + "/ponds")
    ) == 18
