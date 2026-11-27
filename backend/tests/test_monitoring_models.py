"""Schema smoke tests; these run without a live PostgreSQL instance."""

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import Base
from app.models import Measurement, Pond, Reading, Threshold


@pytest.fixture
def session():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def test_core_tables_are_registered():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    assert set(inspect(engine).get_table_names()) == {
        "ponds", "devices", "readings", "measurements", "measurement_evidence", "thresholds", "alerts",
        "actions", "action_events", "pond_contexts", "predictions",
        "aerators", "aerator_commands", "aerator_command_events", "app_users",
        "registration_invitations", "notification_reads", "hosted_demo_state",
    }
    engine.dispose()


def test_reading_can_contain_only_one_measured_parameter(session):
    session.add(Pond(id="P001", name="Kolam A"))
    session.flush()
    reading = Reading(
        pond_id="P001",
        source_type="simulation",
        source_identifier="SIM-001",
        recorded_at=datetime.now(timezone.utc),
    )
    session.add(reading)
    session.flush()
    session.add(Measurement(reading_id=reading.id, parameter_code="PH", value=Decimal("7.800")))
    session.commit()


def test_reading_requires_traceable_source(session):
    session.add(Pond(id="P001", name="Kolam A"))
    session.flush()
    session.add(Reading(
        pond_id="P001", source_type="manual", recorded_at=datetime.now(timezone.utc)
    ))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_threshold_rejects_inverted_bounds(session):
    session.add(Pond(id="P001", name="Kolam A"))
    session.flush()
    session.add(Threshold(
        pond_id="P001", parameter_code="PH",
        min_value=Decimal("9.000"), max_value=Decimal("7.000"),
    ))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()
