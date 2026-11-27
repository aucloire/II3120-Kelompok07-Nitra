"""Feature contract shared by training and hosted demonstration inference."""

from backend.app.services.model_inference import (
    FEATURE_NAMES as FEATURE_NAMES,
    FEATURE_VERSION as FEATURE_VERSION,
    HISTORY_POINTS as HISTORY_POINTS,
    HORIZON_MINUTES as HORIZON_MINUTES,
    HORIZON_POINTS as HORIZON_POINTS,
    INTERVAL_MINUTES as INTERVAL_MINUTES,
    checked_value as checked_value,
    feature_vector as feature_vector,
)
