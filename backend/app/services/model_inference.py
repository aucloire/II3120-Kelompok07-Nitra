"""Non-executable representation of the trained synthetic Random Forests."""

import json
import math
import re
import struct
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

HISTORY_POINTS = 12
INTERVAL_MINUTES = 5
HORIZON_MINUTES = 60
HORIZON_POINTS = HORIZON_MINUTES // INTERVAL_MINUTES
FEATURE_NAMES = tuple(f"lag_{i}" for i in range(HISTORY_POINTS)) + (
    "mean", "range", "change_15m", "change_55m", "slope_per_sample",
)
FEATURE_VERSION = "demo-do-lags-v1"


def checked_value(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("DO must be numeric")
    result = float(value)
    if not math.isfinite(result) or not 0 <= result <= 40:
        raise ValueError("DO is outside the backend engineering plausibility range")
    return result


def feature_vector(history: Sequence[float]) -> list[float]:
    """Oldest-to-newest history, using only observations at or before the origin."""
    if len(history) != HISTORY_POINTS:
        raise ValueError(f"Exactly {HISTORY_POINTS} readings are required")
    values = [checked_value(value) for value in history]
    mean = sum(values) / HISTORY_POINTS
    center = (HISTORY_POINTS - 1) / 2
    slope = sum((i - center) * (v - mean) for i, v in enumerate(values)) / sum(
        (i - center) ** 2 for i in range(HISTORY_POINTS)
    )
    return list(reversed(values)) + [
        mean, max(values) - min(values), values[-1] - values[-4],
        values[-1] - values[0], slope,
    ]


MODEL_DIR = Path(__file__).resolve().parents[1] / "demo_models"
CODES = ("DO", "PH", "TEMPERATURE")
SCHEMA = "nitra-hosted-forest-v1"
MAX_BYTES = 12_000_000


def _float32(value: float) -> float:
    return struct.unpack("!f", struct.pack("!f", value))[0]


def validate_forest(data: dict, code: str) -> dict:
    if (not isinstance(data, dict) or code not in CODES or data.get("schema") != SCHEMA
            or data.get("parameterCode") != code or data.get("featureNames") != list(FEATURE_NAMES)
            or data.get("scope") != "synthetic_demonstration_only"
            or data.get("deploymentEligible") is not False
            or data.get("modelVersion") != f"demo-{code.lower()}-random-forest-v1"
            or data.get("featureVersion") != ("demo-do-lags-v1" if code == "DO" else "demo-water-lags-v1")
            or data.get("generatorVersion") != ("synthetic-do-v1" if code == "DO" else "synthetic-aux-v1")
            or data.get("historyPoints") != 12 or data.get("intervalMinutes") != 5
            or data.get("horizonMinutes") != 60 or data.get("predictionKind") != "delta_from_latest"):
        raise ValueError("Incompatible hosted forest manifest")
    for key in ("artifactSha256", "datasetSha256"):
        if not isinstance(data.get(key), str) or not re.fullmatch(r"[0-9a-f]{64}", data[key]):
            raise ValueError("Invalid source model checksum")
    trees = data.get("trees")
    if not isinstance(trees, list) or len(trees) != 80:
        raise ValueError("Expected 80 trained trees")
    for tree in trees:
        if not isinstance(tree, list) or not 1 <= len(tree) <= 8191:
            raise ValueError("Invalid tree size")
        for i, node in enumerate(tree):
            if not isinstance(node, list) or len(node) not in (1, 4):
                raise ValueError("Malformed tree node")
            if len(node) == 1:
                if not isinstance(node[0], (float, int)) or not math.isfinite(node[0]):
                    raise ValueError("Invalid leaf")
            else:
                feature, threshold, left, right = node
                if (type(feature) is not int or not 0 <= feature < len(FEATURE_NAMES)
                        or not isinstance(threshold, (int, float)) or not math.isfinite(threshold)
                        or type(left) is not int or type(right) is not int
                        or not i < left < len(tree) or not i < right < len(tree) or left == right):
                    raise ValueError("Invalid split")
    return data


@lru_cache(maxsize=3)
def load_forest(code: str) -> dict:
    if code not in CODES:
        raise ValueError("Unsupported hosted parameter")
    path = MODEL_DIR / f"{code.lower()}.json"
    try:
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("Hosted model exceeds size budget")
        return validate_forest(json.loads(path.read_text(encoding="utf-8")), code)
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        raise ValueError(f"Hosted {code} model unavailable or incompatible") from exc


def predict_delta(forest: dict, features: list[float]) -> float:
    # sklearn decision-tree prediction casts input to float32, not its thresholds.
    if len(features) != len(FEATURE_NAMES) or not all(math.isfinite(v) for v in features):
        raise ValueError("Invalid model features")
    values = [_float32(v) for v in features]
    total = 0.0
    for tree in forest["trees"]:
        index = 0
        for _ in range(13):
            node = tree[index]
            if len(node) == 1:
                total += node[0]
                break
            feature, threshold, left, right = node
            index = left if values[feature] <= threshold else right
        else:
            raise ValueError("Unexpected trained tree depth")
    return total / len(forest["trees"])


def forecast_value(forest: dict, values: list[float], code: str) -> float:
    result = values[-1] + predict_delta(forest, feature_vector(values))
    if not math.isfinite(result) or not 0 <= result <= (14 if code == "PH" else 40):
        raise ValueError("Invalid hosted model output")
    return round(result, 3)
