"""Feature contract shared by training and demonstration inference."""

import math
from collections.abc import Sequence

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
