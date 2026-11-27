from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.services.model_inference import (
    FEATURE_NAMES,
    SCHEMA,
    feature_vector,
    forecast_value,
    predict_delta,
    validate_forest,
)
from app.services.synthetic_telemetry import INTERVAL, MAX_CATCH_UP, due_times, next_values


def forest(code="DO"):
    return {
        "schema": SCHEMA, "parameterCode": code, "featureNames": list(FEATURE_NAMES),
        "scope": "synthetic_demonstration_only", "deploymentEligible": False,
        "modelVersion": f"demo-{code.lower()}-random-forest-v1", "artifactSha256": "a"*64,
        "datasetSha256": "b"*64, "historyPoints": 12, "intervalMinutes": 5,
        "horizonMinutes": 60, "predictionKind": "delta_from_latest",
        "featureVersion": "demo-do-lags-v1" if code == "DO" else "demo-water-lags-v1",
        "generatorVersion": "synthetic-do-v1" if code == "DO" else "synthetic-aux-v1",
        "trees": [[[0, 4.0, 1, 2], [-0.25], [0.25]] for _ in range(80)],
    }


def test_tree_split_matches_float32_input_semantics():
    data = validate_forest(forest(), "DO")
    assert predict_delta(data, [4.00000001] * 17) == -0.25
    assert predict_delta(data, [4.000001] * 17) == 0.25
    assert forecast_value(data, [3.9] * 12, "DO") == 3.65
    assert len(feature_vector([3.9] * 12)) == 17


def test_reject_invalid_forest():
    data = forest()
    data["trees"][0][0][2] = 0
    with pytest.raises(ValueError, match="split"):
        validate_forest(data, "DO")
    data = forest()
    data["deploymentEligible"] = True
    with pytest.raises(ValueError, match="manifest"):
        validate_forest(data, "DO")
    with pytest.raises(ValueError, match="features"):
        predict_delta(forest(), [float("nan")] * 17)


def test_trajectory_has_continuous_bounded_transitions():
    stamp = datetime.now(timezone.utc)
    values = {"DO": Decimal("5.5"), "PH": Decimal("7.6"), "TEMPERATURE": Decimal("28")}
    low = next_values(values, "decline", 0, stamp)
    assert low["DO"] == Decimal("5.200")
    assert next_values(low, "hold", 0, stamp) == low
    assert next_values(low, "recover", 0, stamp)["DO"] > low["DO"]
    observations = []
    for i in range(200):
        previous = values
        values = next_values(values, "automatic", i, stamp + INTERVAL*i)
        observations.append(values["DO"])
        assert abs(values["DO"] - previous["DO"]) <= Decimal("0.180")
    assert min(observations) <= Decimal("3.0") and max(observations) >= Decimal("6.2")


def test_clock_preserves_grid_and_bounds_catch_up():
    now = datetime.now(timezone.utc).replace(microsecond=0)
    origin = now - timedelta(minutes=11)
    assert due_times(origin, now, resume_pending=False, changed_at=origin) == [origin+INTERVAL, origin+2*INTERVAL]
    origin = now - timedelta(days=5)
    recovered = due_times(origin, now, resume_pending=False, changed_at=origin)
    assert len(recovered) == MAX_CATCH_UP
    assert recovered[-1] == now and recovered[0] > origin
    assert all(b-a == INTERVAL for a,b in zip(recovered, recovered[1:]))
    assert due_times(origin, now, resume_pending=True, changed_at=now) == [now]
    assert due_times(now, now, resume_pending=False, changed_at=now) == []
    with pytest.raises(ValueError, match="future"):
        due_times(now+INTERVAL, now, resume_pending=False, changed_at=now)
