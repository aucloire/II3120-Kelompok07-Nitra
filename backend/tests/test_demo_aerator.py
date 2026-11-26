"""Software controller lifecycle, scope and interaction with the demo history."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.hybrid import DEMO_POND_ID, DEMO_POND_NAME
from app.db import Base
from app.models import Aerator, AeratorCommand, AeratorCommandEvent, Alert, Pond, Reading
from app.schemas.aerators import AeratorCommandCreate
from app.scripts import seed_demo_history
from app.scripts.run_demo_scenario import advance
from app.services.aerators import queue_aerator_command
from app.services.demo_aerator import AERATOR_ID, ORIGINAL_NAME, SIMULATED_NAME, tick
from app.services.demo_forecast import history


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("NITRA_ENABLE_DEMO_FORECASTS", "1")
    monkeypatch.setenv("NITRA_READING_MAX_AGE_MINUTES", "60")
    monkeypatch.setenv("NITRA_AERATOR_COMMAND_TTL_SECONDS", "300")
    engine = create_engine("sqlite+pysqlite://")
    Base.metadata.create_all(engine)
    with Session(engine, autoflush=False) as session:
        session.add(Pond(id=DEMO_POND_ID, name=DEMO_POND_NAME))
        session.flush()
        session.add(Aerator(id=AERATOR_ID, pond_id=DEMO_POND_ID, name=ORIGINAL_NAME))
        session.commit()
        yield session
    engine.dispose()


def seed(db, monkeypatch, scenario="declining", minutes=0):
    anchor = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=minutes)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return anchor if tz is not None else anchor.replace(tzinfo=None)

    with monkeypatch.context() as patch:
        patch.setattr(seed_demo_history, "datetime", Clock)
        seed_demo_history.seed_history(db, scenario=scenario, confirmed=True)
        db.commit()


def request(db, target="on"):
    return queue_aerator_command(db, DEMO_POND_ID, AERATOR_ID,
                                 AeratorCommandCreate(targetState=target, reason="Software demonstration"),
                                 None)


def apply_tick(db):
    result = tick(db, confirmed=True)
    db.commit()
    return result


def test_idle_does_not_create_commands(db, monkeypatch):
    seed(db, monkeypatch)
    assert apply_tick(db)["status"] == "idle"
    assert db.get(Aerator, AERATOR_ID).name == SIMULATED_NAME
    assert db.scalar(select(AeratorCommand)) is None
    assert db.scalar(select(AeratorCommandEvent)) is None


def test_human_on_and_off_lifecycle(db, monkeypatch):
    seed(db, monkeypatch)
    for target in ("on", "off"):
        command = request(db, target)
        assert apply_tick(db)["status"] == "dispatched"
        result = apply_tick(db)
        assert result["status"] == "executed" and result["reportedState"] == target
        assert result["physicalStateVerified"] is False
        assert apply_tick(db)["status"] == "idle"
        db.refresh(command)
        assert command.confirmation_level == "controller_reported"
        events = db.scalars(select(AeratorCommandEvent).where(
            AeratorCommandEvent.command_id == command.id).order_by(AeratorCommandEvent.id)).all()
        assert [(e.status, e.actor_role) for e in events] == [
            ("queued", "manager_key"), ("dispatched", "controller"), ("executed", "controller")]
        aerator = db.get(Aerator, AERATOR_ID)
        assert aerator.connection_status == "disconnected"
        assert aerator.physical_state_verified is False
        assert aerator.reported_state == target
    assert len(db.scalars(select(Reading)).all()) == 73
    assert history(db, datetime.now(timezone.utc), DEMO_POND_ID)["readings"][-1]["value"] == 4.8


def test_expired_request_is_not_executed(db, monkeypatch):
    seed(db, monkeypatch)
    command = request(db)
    now = datetime.now(timezone.utc)
    command.created_at = now - timedelta(minutes=10)
    command.expires_at = now - timedelta(minutes=5)
    db.commit()
    assert apply_tick(db)["status"] == "expired"
    db.refresh(command)
    assert command.command_status == "expired"
    assert db.get(Aerator, AERATOR_ID).reported_state == "unknown"


@pytest.mark.parametrize("connection, verified", [("connected", False), ("disconnected", True)])
def test_physical_equipment_refused(db, monkeypatch, connection, verified):
    seed(db, monkeypatch)
    aerator = db.get(Aerator, AERATOR_ID)
    aerator.connection_status = connection
    aerator.physical_state_verified = verified
    if verified:
        aerator.confirmation_level = "physical_verified"
    db.commit()
    with pytest.raises(ValueError, match="unconnected"):
        tick(db, confirmed=True)


def test_requires_opt_in_and_development(db, monkeypatch):
    seed(db, monkeypatch)
    with pytest.raises(ValueError, match="confirmation"):
        tick(db, confirmed=False)
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(ValueError, match="development"):
        tick(db, confirmed=True)
    assert db.get(Aerator, AERATOR_ID).name == ORIGINAL_NAME


def test_rejects_missing_human_event(db, monkeypatch):
    seed(db, monkeypatch)
    now = datetime.now(timezone.utc)
    db.add(AeratorCommand(pond_id=DEMO_POND_ID, aerator_id=AERATOR_ID,
                          target_state="on", reason="No human request", command_status="queued",
                          created_at=now, expires_at=now + timedelta(minutes=5)))
    db.commit()
    with pytest.raises(ValueError, match="human request"):
        tick(db, confirmed=True)
    db.rollback()
    assert db.scalar(select(AeratorCommand)).command_status == "queued"


def test_rejects_non_synthetic_history(db, monkeypatch):
    seed(db, monkeypatch)
    db.add(Reading(pond_id=DEMO_POND_ID, source_type="manual", source_identifier="OTHER",
                   recorded_at=datetime.now(timezone.utc), validation_status="valid"))
    db.commit()
    with pytest.raises(ValueError, match="non-synthetic"):
        tick(db, confirmed=True)


def test_controller_does_not_change_do_and_recovery_remains_manual(db, monkeypatch):
    seed(db, monkeypatch, scenario="low", minutes=5)
    alert = db.scalar(select(Alert).where(Alert.alert_type == "actual", Alert.status == "active"))
    assert alert is not None
    assert alert.observed_value == Decimal("3.93")
    request(db)
    apply_tick(db)
    apply_tick(db)
    assert len(db.scalars(select(Reading)).all()) == 73
    assert alert.status == "active"
    result = advance(db, mode="recover")
    db.commit()
    assert result["values"]["DO"] == 4.2
    db.refresh(alert)
    assert alert.status == "resolved"
    assert db.get(Aerator, AERATOR_ID).reported_state == "on"


def test_transaction_rollback(db, monkeypatch):
    seed(db, monkeypatch)
    command = request(db)
    assert tick(db, confirmed=True)["status"] == "dispatched"
    db.rollback()
    db.refresh(command)
    assert command.command_status == "queued"
    assert len(db.scalars(select(AeratorCommandEvent)).all()) == 1
