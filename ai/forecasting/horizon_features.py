"""Leakage-safe research features and temporal splits for direct multi-hour forecasts.

All input timestamps are source-local labels, *not* verified UTC instants.
Feature values never use timestamps later than the forecast origin.
"""

from dataclasses import dataclass
from datetime import datetime
import math

import numpy as np

from ai.forecasting.experiment import FORECAST_PARAMETERS
from ai.forecasting.features import from_epoch

SUPPORTED_STEPS = (300, 3600)
SUPPORTED_HOURS = (1, 3, 6, 12, 24)
LOOKBACK_SECONDS = 24 * 3600
TARGET_LAG_HOURS = (0, 1, 3, 6, 12, 24)
AUXILIARY_LAG_HOURS = (0, 1, 6, 24)
CORE_PARAMETERS = ("DO", "PH", "TEMPERATURE")
MIN_SPLIT_SAMPLES = 20
FEATURE_SCHEMA = "nitra-direct-horizon-v1"


@dataclass(frozen=True)
class HorizonWindows:
    features: np.ndarray
    labels: np.ndarray
    origins: np.ndarray
    target_times: np.ndarray
    persistence: np.ndarray
    seasonal_naive: np.ndarray
    feature_names: tuple[str, ...]


def feature_names(parameter: str, auxiliaries: tuple[str, ...]) -> tuple[str, ...]:
    return (
        *(f"{parameter}.lag_{lag}h" for lag in TARGET_LAG_HOURS),
        f"{parameter}.rolling_1h_mean",
        f"{parameter}.rolling_1h_std",
        "origin.hour_sin",
        "origin.hour_cos",
        f"{parameter}.seasonal_24h_reference",
        *(f"{code}.lag_{lag}h" for code in auxiliaries for lag in AUXILIARY_LAG_HOURS),
    )


def build_horizon_windows(
    data: dict[str, dict[int, float]],
    parameter: str,
    *,
    step_seconds: int,
    horizon_hours: int,
    auxiliaries: tuple[str, ...] = (),
) -> HorizonWindows:
    """Use exact observed lags and a past-only seasonal reference; never impute.

    The 24-hour seasonal baseline uses the value at origin + horizon - 24h.
    This timestamp never exceeds origin for the supported 1h..24h horizons.
    All candidates share exactly these rows, preventing sample-selection bias.
    """
    if step_seconds not in SUPPORTED_STEPS:
        raise ValueError("Only five-minute and hourly sampling are supported")
    if isinstance(horizon_hours, bool) or horizon_hours not in SUPPORTED_HOURS:
        raise ValueError("Unsupported forecast horizon; choose 1, 3, 6, 12 or 24 hours")
    if parameter not in FORECAST_PARAMETERS:
        raise ValueError("Unsupported forecast parameter")
    if (len(set(auxiliaries)) != len(auxiliaries)
            or parameter in auxiliaries
            or any(code not in CORE_PARAMETERS for code in auxiliaries)):
        raise ValueError("Auxiliaries must be unique, valid core parameters other than the target")
    names = feature_names(parameter, auxiliaries)
    observed = data.get(parameter, {})
    features: list[list[float]] = []
    labels: list[float] = []
    origins: list[int] = []
    target_times: list[int] = []
    persist: list[float] = []
    seasonal: list[float] = []
    recent_offsets = range(3600 // step_seconds + 1)

    for origin in sorted(observed):
        if origin % step_seconds:
            continue
        future_at = origin + horizon_hours * 3600
        season_at = future_at - LOOKBACK_SECONDS
        label = observed.get(future_at)
        season = observed.get(season_at)
        target_lags = [observed.get(origin - h * 3600) for h in TARGET_LAG_HOURS]
        recent = [observed.get(origin - i * step_seconds) for i in recent_offsets]
        auxiliary_lags = [
            data.get(code, {}).get(origin - h * 3600)
            for code in auxiliaries for h in AUXILIARY_LAG_HOURS
        ]
        needed = [label, season, *target_lags, *recent, *auxiliary_lags]
        if any(value is None or not math.isfinite(float(value)) for value in needed):
            continue
        local: datetime = from_epoch(origin)
        hour = local.hour + local.minute / 60
        row = [
            *target_lags,
            float(np.mean(recent)), float(np.std(recent)),
            math.sin(2 * math.pi * hour / 24),
            math.cos(2 * math.pi * hour / 24),
            season, *auxiliary_lags,
        ]
        features.append(row)
        labels.append(float(label))
        origins.append(origin)
        target_times.append(future_at)
        persist.append(float(target_lags[0]))
        seasonal.append(float(season))

    return HorizonWindows(
        features=np.asarray(features, dtype=float).reshape(-1, len(names)),
        labels=np.asarray(labels, dtype=float),
        origins=np.asarray(origins, dtype=np.int64),
        target_times=np.asarray(target_times, dtype=np.int64),
        persistence=np.asarray(persist, dtype=float),
        seasonal_naive=np.asarray(seasonal, dtype=float),
        feature_names=names,
    )


def purged_horizon_split(windows: HorizonWindows) -> dict[str, np.ndarray]:
    """Disjoint train/validation/test *feature-to-label* time intervals.

    Earlier labels must occur before the next split's *oldest feature*, not
    merely before the next split's origin. This protects all 24h lag features
    and up-to-24h future targets against boundary overlap.
    """
    count = len(windows.origins)
    if count < 100:
        raise ValueError("At least 100 exact-time forecast windows are required")
    train_end = int(count * 0.65)
    validation_end = int(count * 0.80)
    val_first_feature = int(windows.origins[train_end]) - LOOKBACK_SECONDS
    test_first_feature = int(windows.origins[validation_end]) - LOOKBACK_SECONDS
    train = np.flatnonzero(windows.target_times[:train_end] < val_first_feature)
    validation = train_end + np.flatnonzero(
        windows.target_times[train_end:validation_end] < test_first_feature
    )
    test = np.arange(validation_end, count, dtype=np.int64)
    if min(len(train), len(validation), len(test)) < MIN_SPLIT_SAMPLES:
        raise ValueError("Insufficient windows after horizon- and lookback-aware purging")
    return {"train": train, "validation": validation, "test": test}


def target_heldout_indices(windows: HorizonWindows) -> np.ndarray:
    """Other pond's final 20% is *scored*, never fitted or used for selection."""
    count = len(windows.origins)
    if count < 100:
        raise ValueError("Target pond has fewer than 100 usable windows")
    holdout = np.arange(int(count * 0.80), count, dtype=np.int64)
    if len(holdout) < MIN_SPLIT_SAMPLES:
        raise ValueError("Target pond has fewer than 20 held-out windows")
    return holdout
