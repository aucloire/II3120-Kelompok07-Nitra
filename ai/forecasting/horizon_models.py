"""Small, deterministic candidates for offline, direct-horizon comparisons."""

import math

from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

CANDIDATE_ORDER = (
    "persistence", "seasonalNaive", "ridge", "gradientBoosting", "randomForest"
)
MINIMUM_RELATIVE_IMPROVEMENT = 0.05


def candidate_estimators() -> dict:
    """Fixed research settings; do not choose hyperparameters using target labels."""
    return {
        "ridge": make_pipeline(StandardScaler(), Ridge(alpha=10.0)),
        "gradientBoosting": HistGradientBoostingRegressor(
            max_iter=80, max_leaf_nodes=15, learning_rate=0.05,
            l2_regularization=1.0, random_state=42,
        ),
        "randomForest": RandomForestRegressor(
            n_estimators=40, max_depth=10, min_samples_leaf=5,
            random_state=42, n_jobs=1,
        ),
    }


def choose_by_validation(
    validation_scores: dict[str, dict[str, float]],
    minimum_relative_improvement: float = MINIMUM_RELATIVE_IMPROVEMENT,
) -> str:
    """MAE selection based only on source validation; tie => simpler model.

    Require at least 5% MAE improvement over persistence by default. For a
    perfect persistence baseline, refuse to promote an alternative model.
    """
    if (isinstance(minimum_relative_improvement, bool)
            or not isinstance(minimum_relative_improvement, (float, int))
            or not math.isfinite(minimum_relative_improvement)
            or not 0 < minimum_relative_improvement < 1):
        raise ValueError("minimum_relative_improvement must lie strictly between 0 and 1")
    if set(validation_scores) != set(CANDIDATE_ORDER):
        raise ValueError("Exactly five candidate validation metrics are required")
    for name in CANDIDATE_ORDER:
        score = validation_scores[name]["mae"]
        if not math.isfinite(score) or score < 0:
            raise ValueError("Validation MAEs must be finite nonnegative numbers")
    baseline = validation_scores["persistence"]["mae"]
    if baseline == 0:
        return "persistence"
    winner, best = "persistence", baseline * (1 - minimum_relative_improvement)
    # Strict improvement also prefers earlier/simple candidates on equal MAE.
    for name in CANDIDATE_ORDER[1:]:
        mae = validation_scores[name]["mae"]
        if mae < best:
            best, winner = mae, name
    return winner
