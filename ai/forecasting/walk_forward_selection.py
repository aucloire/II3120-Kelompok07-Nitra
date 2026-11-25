"""Source-only, expanding-window model selection for research forecasts.

Fold train labels must precede the oldest input feature in that fold's
validation interval. The entire fold-development region is also separated
from source test features, so neither future labels nor lagged inputs cross
holdout boundaries. No target-pond data is accepted by this module.
"""

import math

import numpy as np

from ai.forecasting.horizon_features import (
    LOOKBACK_SECONDS,
    MIN_SPLIT_SAMPLES,
    HorizonWindows,
)
from ai.forecasting.horizon_models import CANDIDATE_ORDER, MINIMUM_RELATIVE_IMPROVEMENT

FOLD_COUNT = 3
MIN_POSITIVE_FOLDS = 2
MAX_FOLD_MAE_REGRESSION = 0.05


def expanding_source_folds(
    windows: HorizonWindows,
) -> tuple[list[dict[str, np.ndarray]], np.ndarray, np.ndarray]:
    """Return 3 expanding folds, a source-only final fit, and source test.

    The last 20% of source windows is never used for fold validation or fit.
    At the development/test boundary, purge *both* the future label horizon
    and the 24-hour feature history. Each fold separately purges its train
    labels against its first validation feature timestamp.
    """
    count = len(windows.origins)
    if count < 100:
        raise ValueError("At least 100 exact-time forecast windows are required")
    test_start = int(count * 0.80)
    test_first_feature = int(windows.origins[test_start]) - LOOKBACK_SECONDS
    safe_development_end = int(np.searchsorted(windows.target_times, test_first_feature))
    if safe_development_end < 2 * FOLD_COUNT * MIN_SPLIT_SAMPLES:
        raise ValueError("Insufficient source history for purged walk-forward selection")
    first_validation = safe_development_end // 2
    boundaries = np.linspace(first_validation, safe_development_end, FOLD_COUNT + 1, dtype=int)
    folds = []
    for start, end in zip(boundaries[:-1], boundaries[1:]):
        first_feature = int(windows.origins[start]) - LOOKBACK_SECONDS
        train = np.flatnonzero(windows.target_times[:start] < first_feature)
        validation = np.arange(start, end, dtype=np.int64)
        if min(len(train), len(validation)) < MIN_SPLIT_SAMPLES:
            raise ValueError("Insufficient windows after walk-forward feature-and-label purging")
        folds.append({"train": train, "validation": validation})
    final_fit = np.arange(safe_development_end, dtype=np.int64)
    source_test = np.arange(test_start, count, dtype=np.int64)
    if min(len(final_fit), len(source_test)) < MIN_SPLIT_SAMPLES:
        raise ValueError("Insufficient fit or source-test windows")
    return folds, final_fit, source_test


def select_from_walk_forward(
    fold_scores: list[dict[str, dict[str, float]]],
    fold_sizes: list[int],
    minimum_relative_improvement: float = MINIMUM_RELATIVE_IMPROVEMENT,
) -> tuple[str, dict[str, dict[str, float]], dict[str, dict]]:
    """Pooled out-of-fold MAE plus a conservative source-only stability gate.

    A non-baseline candidate must reduce pooled MAE by at least the threshold,
    win against persistence on at least two folds, and never increase a fold's
    MAE by more than 5%. Ties favor the simpler candidate. When persistence
    has zero MAE on any fold, alternatives are considered ineligible.
    """
    if (isinstance(minimum_relative_improvement, bool)
            or not isinstance(minimum_relative_improvement, (int, float))
            or not math.isfinite(minimum_relative_improvement)
            or not 0 < minimum_relative_improvement < 1):
        raise ValueError("minimum_relative_improvement must lie in (0, 1)")
    if len(fold_scores) != FOLD_COUNT or len(fold_sizes) != FOLD_COUNT:
        raise ValueError("Exactly three fold metrics and sizes are required")
    total = 0
    for scores, count in zip(fold_scores, fold_sizes):
        if type(count) is not int or count < MIN_SPLIT_SAMPLES:
            raise ValueError("Each validation fold must have at least 20 windows")
        if not isinstance(scores, dict) or set(scores) != set(CANDIDATE_ORDER):
            raise ValueError("Each fold must contain all five candidates")
        for candidate in CANDIDATE_ORDER:
            row = scores[candidate]
            if not isinstance(row, dict):
                raise ValueError("Candidate score must be an object")
            for metric in ("mae", "rmse"):
                value = row.get(metric)
                if (isinstance(value, bool) or not isinstance(value, (int, float))
                        or not math.isfinite(value) or value < 0):
                    raise ValueError("Fold MAE and RMSE must be finite nonnegative values")
        total += count
    pooled = {
        candidate: {
            "mae": sum(row[candidate]["mae"] * size
                       for row, size in zip(fold_scores, fold_sizes)) / total,
            "rmse": math.sqrt(sum(row[candidate]["rmse"] ** 2 * size
                                  for row, size in zip(fold_scores, fold_sizes)) / total),
        }
        for candidate in CANDIDATE_ORDER
    }
    baseline = pooled["persistence"]["mae"]
    diagnostics: dict[str, dict] = {}
    selected, best_mae = "persistence", baseline * (1 - minimum_relative_improvement)
    for candidate in CANDIDATE_ORDER[1:]:
        fold_gains = [
            (base["persistence"]["mae"] - base[candidate]["mae"])
            / base["persistence"]["mae"]
            if base["persistence"]["mae"] > 0 else None
            for base in fold_scores
        ]
        positive = sum(gain is not None and gain > 0 for gain in fold_gains)
        stable = (all(gain is not None for gain in fold_gains)
                  and positive >= MIN_POSITIVE_FOLDS
                  and min(fold_gains) >= -MAX_FOLD_MAE_REGRESSION)
        pooled_gain = (baseline - pooled[candidate]["mae"]) / baseline if baseline else None
        eligible = (stable and pooled_gain is not None
                    and pooled_gain >= minimum_relative_improvement)
        diagnostics[candidate] = {
            "positiveFolds": positive,
            "foldImprovementPercentVsPersistence": [
                100 * gain if gain is not None else None for gain in fold_gains
            ],
            "pooledImprovementPercentVsPersistence": (
                100 * pooled_gain if pooled_gain is not None else None
            ),
            "eligible": eligible,
        }
        if eligible and pooled[candidate]["mae"] < best_mae:
            best_mae, selected = pooled[candidate]["mae"], candidate
    return selected, pooled, diagnostics
