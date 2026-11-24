"""One feature schema shared by offline training and research inference."""

import math
from datetime import datetime, timedelta

import numpy as np

FEATURE_SCHEMA_VERSION = "nitra-history6-time-v1"
HISTORY_POINTS = 6
FEATURE_COUNT = HISTORY_POINTS + 5
EPOCH = datetime(1970, 1, 1)


def feature_vector(latest_first: list[float], origin: datetime) -> np.ndarray:
    if len(latest_first) != HISTORY_POINTS:
        raise ValueError(f"Exactly {HISTORY_POINTS} historical values are required")
    if origin.tzinfo is not None or origin.utcoffset() is not None:
        raise ValueError("Source-local timestamp must be timezone-naive for this research model")
    values = np.asarray(latest_first, dtype=float)
    if not np.all(np.isfinite(values)):
        raise ValueError("Historical values must be finite")
    hour = origin.hour + origin.minute / 60
    return np.asarray(
        [
            *values,
            float(values[0] - values[1]),
            float(np.mean(values)),
            float(np.std(values)),
            math.sin(2 * math.pi * hour / 24),
            math.cos(2 * math.pi * hour / 24),
        ],
        dtype=float,
    )


def from_epoch(seconds: int) -> datetime:
    return EPOCH + timedelta(seconds=int(seconds))
