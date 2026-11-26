from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.hybrid import DEVICE_ID, DO_SOURCE_ID, POND_ID, allowed_hybrid_reading
from app.db import Base
from app.models import Aerator, Alert, Device, Reading, Threshold
from app.schemas.monitoring import ReadingCreate
from app.scripts.seed_demo import seed_demo
from app.scripts.seed_hybrid import seed_hybrid
from app.services.alerts import get_recommendations
from app.services.monitoring import get_latest_readings, save_reading


def reading(source, identity, values):
    units = {"DO": "mg/L", "PH": None, "TEMPERATURE": "°C", "SALINITY": "ppt"}
    field = "deviceId" if source == "iot" else "sourceIdentifier"
    return ReadingCreate.model_validate({
        "sourceType": source,
        field: identity,
        "recordedAt": datetime.now(timezone.utc).isoformat(),
        "measurements": [
            {"parameterCode": code, "value": value, "unit": units[code]}
            for code, value in values.items()
        ],
    })


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv("NITRA_READING_MAX_AGE_MINUTES", "60")
    engine = create_engine("sqlite+pysqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed_demo(session)
        seed_hybrid(session)
        yield session
    engine.dispose()


def test_hybrid_source_policy():
    assert allowed_hybrid_reading(POND_ID, reading("iot", DEVICE_ID, {"PH": 7.2}))
    assert allowed_hybrid_reading(POND_ID, reading("simulation", DO_SOURCE_ID, {"DO": 3.5}))
    assert not allowed_hybrid_reading(POND_ID, reading("iot", DEVICE_ID, {"DO": 3.5}))
    assert not allowed_hybrid_reading(POND_ID, reading("simulation", DO_SOURCE_ID, {"SALINITY": 20}))
    assert not allowed_hybrid_reading(POND_ID, reading("simulation", "SIM-001", {"DO": 3.5}))
    assert not allowed_hybrid_reading(POND_ID, reading("manual", "OPERATOR", {"PH": 7.2}))
    assert not allowed_hybrid_reading("P001", reading("simulation", DO_SOURCE_ID, {"DO": 3.5}))
    assert allowed_hybrid_reading("P001", reading("simulation", "SIM-001", {"SALINITY": 20}))


def test_hybrid_seed_does_not_modify_existing_demo(db):
    seed_hybrid(db)
    assert db.get(Device, DEVICE_ID).pond_id == POND_ID
    assert db.get(Device, "SEN-001").pond_id == "P001"
    assert db.scalar(select(Aerator).where(Aerator.pond_id == POND_ID)) is None
    assert db.scalar(select(Reading).where(Reading.pond_id == POND_ID)) is None


def test_hybrid_ingestion_and_nonoperational_do_alert(db):
    db.add(Threshold(pond_id=POND_ID, parameter_code="DO", min_value=Decimal("4"), unit="mg/L"))
    db.commit()
    save_reading(db, POND_ID, reading("iot", DEVICE_ID, {"PH": 7.2, "TEMPERATURE": 25}))
    save_reading(db, POND_ID, reading("simulation", DO_SOURCE_ID, {"DO": 3.5}))
    latest = {row["parameterCode"].value: row for row in get_latest_readings(db, POND_ID)["readings"]}
    assert latest["DO"]["sourceType"] == "simulation"
    assert latest["PH"]["sourceType"] == latest["TEMPERATURE"]["sourceType"] == "iot"
    assert latest["SALINITY"]["validationStatus"] == "unavailable"
    alert = db.scalar(select(Alert).where(Alert.pond_id == POND_ID))
    assert alert.status == "active"
    assert get_recommendations(db, POND_ID)["recommendations"] == []
    save_reading(db, POND_ID, reading("simulation", DO_SOURCE_ID, {"DO": 6}))
    db.refresh(alert)
    assert alert.status == "resolved"
    with pytest.raises(HTTPException) as error:
        save_reading(db, POND_ID, reading("simulation", DO_SOURCE_ID, {"PH": 7.2}))
    assert error.value.status_code == 422
