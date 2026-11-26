"""Parameter-scoped publication and read-side safety for synthetic forecasts."""

import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select
from test_demo_history import db as db
from test_demo_history import seed

from app.core.hybrid import DEMO_POND_ID, POND_ID
from app.models import Measurement, Prediction
from app.schemas.monitoring import ParameterCode
from app.services.demo_forecast import history
from app.services.predictions import get_latest_predictions, record_prediction


def publish(db, code, *, version_code=None, pond=DEMO_POND_ID):
    now = datetime.now(timezone.utc)
    row = history(db, now, DEMO_POND_ID, code.value)["readings"][-1]
    return record_prediction(
        db, pond_id=pond, parameter_code=code, predicted_value=Decimal(str(row["value"])),
        generated_at=now, target_at=datetime.fromisoformat(row["recordedAt"]) + timedelta(hours=1),
        horizon_minutes=60, model_version=f"demo-{version_code or code.value.lower()}-random-forest-v1-0123456789ab",
        source_reading_id=row["readingId"],
    )


def test_parameter_independent_publication(db):
    seed(db)
    for code in (ParameterCode.PH, ParameterCode.TEMPERATURE):
        publish(db, code)
    db.commit()
    rows = {r["parameterCode"]: r for r in get_latest_predictions(db, DEMO_POND_ID, None)["predictions"]}
    assert rows[ParameterCode.PH]["predictionStatus"] == "valid"
    assert rows[ParameterCode.TEMPERATURE]["predictionStatus"] == "valid"
    assert rows[ParameterCode.SALINITY]["predictionStatus"] == "unavailable"
    assert rows[ParameterCode.DO]["predictionStatus"] == "unavailable"


def test_bad_parameter_version_rejected(db):
    seed(db)
    with pytest.raises(ValueError, match="scope"):
        publish(db, ParameterCode.PH, version_code="temperature")


def test_hybrid_and_salinity_history_rejected(db):
    seed(db)
    for pond, code in ((POND_ID, "PH"), (POND_ID, "TEMPERATURE"), (DEMO_POND_ID, "SALINITY")):
        with pytest.raises(ValueError, match="scope"):
            history(db, datetime.now(timezone.utc), pond, code)


def test_bad_ph_input_hides_only_ph_forecast(db):
    seed(db)
    for code in (ParameterCode.PH, ParameterCode.TEMPERATURE):
        publish(db, code)
    db.commit()
    row = db.scalar(select(Measurement).where(Measurement.parameter_code == "PH")
                    .order_by(Measurement.id.desc()).limit(1))
    row.validation_status = "invalid"
    db.commit()
    rows = {r["parameterCode"]: r for r in get_latest_predictions(db, DEMO_POND_ID, None)["predictions"]}
    assert rows[ParameterCode.PH]["predictionStatus"] == "unavailable"
    assert rows[ParameterCode.TEMPERATURE]["predictionStatus"] == "valid"


def test_real_auxiliary_models_and_idempotency(db):
    root = os.getenv("NITRA_DEMO_TEST_AUX_ROOT")
    if not root:
        pytest.skip("Requires self-trained auxiliary artifacts")
    from app.scripts.run_demo_forecast import run_once

    seed(db)
    for code in (ParameterCode.PH, ParameterCode.TEMPERATURE):
        model = Path(root) / code.value.lower()
        result = run_once(db, model, trusted=True, pond_id=DEMO_POND_ID, parameter_code=code)
        db.commit()
        assert result["status"] == "published"
        assert result["parameterCode"] == code.value
        assert result["deploymentEligible"] is False
        again = run_once(db, model, trusted=True, pond_id=DEMO_POND_ID, parameter_code=code)
        assert again["status"] == "already_published"
        assert again["predictionId"] == result["predictionId"]
        db.commit()
    assert len(db.scalars(select(Prediction)).all()) == 2
