from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_auth_security import manager, operator
from test_hosted_model import forest

from app.core.config import validate_hosted_config
from app.models import AppUser, Measurement, Prediction, Reading, SimulationState
from app.scripts import initialize_hosted_demo
from app.scripts.seed_hybrid import seed_hybrid
from app.services import simulation

ROOT = "/api/v1"


def configure(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("NITRA_ENABLE_HOSTED_DEMO", "1")
    monkeypatch.setenv("NITRA_ENABLE_DEMO_FORECASTS", "0")
    monkeypatch.setenv("NITRA_HOSTED_DEMO_DATABASE", "nitra_demo_test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://localhost/nitra_demo_test")
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    monkeypatch.setenv("NITRA_ENABLE_HOSTED_HYBRID_DO", "1")
    monkeypatch.delenv("NITRA_DEMO_PRESENTER_USER_IDS", raising=False)


def setup_history(engine, monkeypatch, *, minutes=5):
    configure(monkeypatch)
    monkeypatch.setattr(initialize_hosted_demo, "HISTORY_LENGTH", 12)
    monkeypatch.setattr(simulation, "load_forest", forest)
    anchor = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=minutes)
    with Session(engine) as db:
        seed_hybrid(db)
        presenter = db.scalar(select(AppUser).where(AppUser.username == "admin"))
        monkeypatch.setenv("NITRA_DEMO_PRESENTER_USER_IDS", presenter.id)
        db.add(SimulationState(pond_id="P001", mode="automatic", paused=False,
                               resume_pending=False, cycle_step=0, changed_at=anchor))
        db.flush()
        initialize_hosted_demo.seed_initial_history(db, anchor)
        db.commit()
    return anchor


def test_hosted_config_fail_closed(monkeypatch):
    configure(monkeypatch)
    validate_hosted_config()
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(ValueError, match="preview"):
        validate_hosted_config()
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("NITRA_HOSTED_DEMO_DATABASE", "nitra")
    with pytest.raises(ValueError, match="nitra_demo_"):
        validate_hosted_config()
    monkeypatch.setenv("NITRA_HOSTED_DEMO_DATABASE", "nitra_demo_test")
    monkeypatch.setenv("NITRA_ENABLE_DEMO_FORECASTS", "1")
    with pytest.raises(ValueError, match="workers"):
        validate_hosted_config()


def test_disabled_and_presenter_authorization(context, monkeypatch):
    client, engine = context
    headers = manager(client)
    monkeypatch.delenv("NITRA_ENABLE_HOSTED_DEMO", raising=False)
    assert client.post(ROOT+"/demo/tick", headers=headers).status_code == 404
    setup_history(engine, monkeypatch)
    operator_headers = operator(client)
    assert client.post(ROOT+"/demo/tick").status_code == 401
    assert client.get(ROOT+"/demo/control", headers=operator_headers).status_code == 403
    assert client.patch(ROOT+"/demo/control", headers=operator_headers, json={"mode":"hold"}).status_code == 403
    assert client.get(ROOT+"/demo/control", headers=headers).status_code == 200
    monkeypatch.delenv("NITRA_DEMO_PRESENTER_USER_IDS")
    assert client.patch(ROOT+"/demo/control", headers=headers, json={"mode":"hold"}).status_code == 403


def test_tick_publishes_once_and_blocks_manual_input(context, monkeypatch):
    client, engine = context
    setup_history(engine, monkeypatch)
    headers = operator(client)
    result = client.post(ROOT+"/demo/tick", headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["readingsAdded"] == 1
    assert result.json()["predictionsAdded"] == 3
    repeat = client.post(ROOT+"/demo/tick", headers=headers).json()
    assert repeat["readingsAdded"] == repeat["predictionsAdded"] == 0
    assert client.post(ROOT+"/ponds/P001/readings", headers=headers, json={
        "sourceType":"manual", "sourceIdentifier":"operator", "recordedAt":datetime.now(timezone.utc).isoformat(),
        "measurements":[{"parameterCode":"DO", "value":5.1, "unit":"mg/L"}],
    }).status_code == 403
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Reading).where(Reading.pond_id == "P001")) == 13
        assert db.scalar(select(func.count()).select_from(Prediction)) == 3
    result = client.get(ROOT+"/ponds/P001/predictions/latest", headers=headers).json()
    assert {item["parameterCode"] for item in result["predictions"] if item["predictionStatus"] == "valid"} == {"DO", "PH", "TEMPERATURE"}


def test_pause_keeps_gap_and_hybrid_is_independent(context, monkeypatch):
    client, engine = context
    anchor = setup_history(engine, monkeypatch, minutes=90)
    headers = manager(client)
    assert client.patch(ROOT+"/demo/control", headers=headers, json={"paused":True}).status_code == 200
    assert client.post(ROOT+"/demo/tick", headers=headers).json()["readingsAdded"] == 0
    assert client.patch(ROOT+"/demo/control", headers=headers, json={"mode":"hold", "paused":False}).status_code == 200
    resumed = client.post(ROOT+"/demo/tick", headers=headers).json()
    assert resumed["readingsAdded"] == 1 and resumed["predictionsAdded"] == 0
    assert datetime.fromisoformat(resumed["latestRecordedAt"]) - anchor > timedelta(minutes=60)
    hybrid = client.post(ROOT+"/demo/tick?pondId=P-HYBRID", headers=headers)
    assert hybrid.status_code == 200, hybrid.text
    assert hybrid.json()["readingsAdded"] == 1
    assert client.post(ROOT+"/demo/tick?pondId=P-HYBRID", headers=headers).json()["readingsAdded"] == 0
    with Session(engine) as db:
        rows = db.execute(select(Reading, Measurement).join(Measurement).where(Reading.pond_id == "P-HYBRID")).all()
        assert len(rows) == 1
        assert rows[0][0].source_identifier == "SIM-DO-001" and rows[0][1].parameter_code == "DO"


def test_idle_catchup_is_bounded_and_chart_limit_scoped(context, monkeypatch):
    client, engine = context
    setup_history(engine, monkeypatch, minutes=24*60)
    headers = manager(client)
    result = client.post(ROOT+"/demo/tick", headers=headers)
    assert result.status_code == 200, result.text
    assert result.json()["readingsAdded"] == 12 and result.json()["predictionsAdded"] == 3
    assert client.get(ROOT+"/ponds/P001/readings?limit=2100", headers=headers).status_code == 422
    now = datetime.now(timezone.utc)
    query = {"limit":2100,"parameterCode":"DO","from":(now-timedelta(days=7)).isoformat(),"to":now.isoformat()}
    assert len(client.get(ROOT+"/ponds/P001/readings", headers=headers, params=query).json()["readings"]) == 24
    assert client.get(ROOT+"/ponds/P-HYBRID/readings", headers=headers, params=query).status_code == 422


def test_hosted_aerator_only_acknowledges_authorized_command(context, monkeypatch):
    client, engine = context
    setup_history(engine, monkeypatch)
    headers = operator(client)
    endpoint = ROOT+"/ponds/P001/aerators/AER-001"
    assert client.post(ROOT+"/demo/tick", headers=headers).json()["commandStatus"] == "idle"
    queued = client.post(endpoint+"/commands", headers={**headers,"Idempotency-Key":"hosted-test-on"},
                         json={"targetState":"on","reason":"Operator authorizes software test"})
    assert queued.status_code == 202, queued.text
    assert client.post(ROOT+"/demo/tick", headers=headers).json()["commandStatus"] == "dispatched"
    assert client.post(ROOT+"/demo/tick", headers=headers).json()["commandStatus"] == "executed"
    assert client.post(ROOT+"/demo/tick", headers=headers).json()["commandStatus"] == "idle"
    actual = client.get(endpoint+"/status", headers=headers).json()
    assert actual["reportedState"] == "on" and actual["connectionStatus"] == "disconnected"
    assert actual["confirmationLevel"] == "controller_reported" and actual["physicalStateVerified"] is False


def test_model_failure_does_not_rollback_other_parameters_or_telemetry(context, monkeypatch):
    client, engine = context
    setup_history(engine, monkeypatch)

    def partial(code):
        if code == "PH":
            raise ValueError("Unavailable model")
        return forest(code)

    monkeypatch.setattr(simulation, "load_forest", partial)
    response = client.post(ROOT+"/demo/tick", headers=manager(client))
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["readingsAdded"] == 1 and result["predictionsAdded"] == 2
    assert result["forecastUnavailable"] == ["PH"]
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Reading).where(Reading.pond_id=="P001")) == 13
        assert db.scalar(select(func.count()).select_from(Prediction)) == 2
