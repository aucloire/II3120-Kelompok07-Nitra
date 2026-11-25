"""Research-only direct multi-horizon forecasts with source-only model selection.

No models, warnings, or predictions are written into Nitra's live backend.
The target pond is used only for held-out evaluation, never for fitting,
validation, feature design, thresholds, or hyperparameter choice.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import sklearn

from ai.forecasting.experiment import FORECAST_PARAMETERS, load_kaggle, load_monteria, scores
from ai.forecasting.horizon_features import (
    CORE_PARAMETERS,
    FEATURE_SCHEMA,
    SUPPORTED_HOURS,
    build_horizon_windows,
    purged_horizon_split,
    target_heldout_indices,
)
from ai.forecasting.horizon_models import (
    CANDIDATE_ORDER,
    MINIMUM_RELATIVE_IMPROVEMENT,
    candidate_estimators,
    choose_by_validation,
)
from ai.forecasting.transfer_validation import _checksum, _duplicate_check
from ai.forecasting.walk_forward_selection import (
    FOLD_COUNT,
    MAX_FOLD_MAE_REGRESSION,
    MIN_POSITIVE_FOLDS,
    expanding_source_folds,
    select_from_walk_forward,
)

SCHEMA_VERSION = "nitra-multi-horizon-v1"


def _relative_mae(baseline: float, comparison: float) -> float | None:
    return (100 * (baseline - comparison) / baseline) if baseline else None


def _score_candidates(
    windows, indices: np.ndarray, estimators: dict
) -> dict[str, dict[str, float]]:
    labels = windows.labels[indices]
    predictions = {
        "persistence": windows.persistence[indices],
        "seasonalNaive": windows.seasonal_naive[indices],
        **{name: model.predict(windows.features[indices]) for name, model in estimators.items()},
    }
    return {name: scores(labels, np.asarray(predictions[name], dtype=float))
            for name in CANDIDATE_ORDER}


def _shared_auxiliaries(
    source: dict[str, dict[int, float]],
    target: dict[str, dict[int, float]],
    parameter: str,
) -> tuple[str, ...]:
    """Use measured DO/PH/temp history; never make salinity a required covariate.

    Missing or sparse salinity must not disable DO, PH, or temperature research.
    An absent core sensor is also not required as a historical input.
    """
    return tuple(code for code in CORE_PARAMETERS if code != parameter
                 and source.get(code) and target.get(code))


def evaluate_multi_horizon(
    source: dict[str, dict[int, float]],
    target: dict[str, dict[int, float]],
    *,
    source_id: str,
    target_id: str,
    step_seconds: int,
    horizons: tuple[int, ...] = SUPPORTED_HOURS,
    minimum_relative_improvement: float = MINIMUM_RELATIVE_IMPROVEMENT,
    selection_method: str = "single_split",
    source_audit: dict | None = None,
    target_audit: dict | None = None,
) -> dict:
    """Evaluate each parameter/horizon independently on exactly matched windows."""
    if (not isinstance(source_id, str) or not isinstance(target_id, str)
            or not source_id.strip() or not target_id.strip() or source_id == target_id):
        raise ValueError("Source and target must identify different nonempty ponds")
    if step_seconds not in (300, 3600):
        raise ValueError("Only five-minute and hourly cadences are supported")
    if (not horizons or len(set(horizons)) != len(horizons)
            or any(type(hour) is not int or hour not in SUPPORTED_HOURS for hour in horizons)):
        raise ValueError("Choose unique horizons from 1,3,6,12,24 hours")
    if (isinstance(minimum_relative_improvement, bool)
            or not isinstance(minimum_relative_improvement, (int, float))
            or not math.isfinite(minimum_relative_improvement)
            or not 0 < minimum_relative_improvement < 1):
        raise ValueError("minimum_relative_improvement must lie in (0, 1)")
    if selection_method not in ("single_split", "walk_forward"):
        raise ValueError("selection_method must be single_split or walk_forward")
    duplicate_audit = _duplicate_check(source, target)
    report = {
        "schemaVersion": SCHEMA_VERSION,
        "researchOnly": True,
        "deploymentEligible": False,
        "fieldValidated": False,
        "source": {"pondId": source_id, "audit": source_audit or {}},
        "target": {"pondId": target_id, "audit": target_audit or {}},
        "duplicateHistoryAudit": duplicate_audit,
        "runtime": {"python": sys.version.split()[0], "numpy": np.__version__,
                    "scikitLearn": sklearn.__version__},
        "horizonsMinutes": [h * 60 for h in horizons],
        "historyIntervalMinutes": step_seconds // 60,
        "featureSchemaVersion": FEATURE_SCHEMA,
        "historyContextHours": 24,
        "selection": {
            "basedOn": "source_validation_only",
            "method": selection_method,
            "walkForwardFolds": FOLD_COUNT if selection_method == "walk_forward" else None,
            "minimumPositiveFolds": MIN_POSITIVE_FOLDS if selection_method == "walk_forward" else None,
            "maximumFoldMaeRegression": MAX_FOLD_MAE_REGRESSION if selection_method == "walk_forward" else None,
            "minimumRelativeMaeImprovement": minimum_relative_improvement,
            "candidatePreferenceOnTie": list(CANDIDATE_ORDER),
            "candidateModels": {
                "ridge": "StandardScaler + Ridge(alpha=10)",
                "gradientBoosting": "HistGradientBoostingRegressor(80 iterations, 15 leaves)",
                "randomForest": "RandomForestRegressor(40 trees, maxDepth=10)",
            },
        },
        "sourceSplit": (
            "3 expanding source-only folds / final 20% source test; 24h feature-and-label purge"
            if selection_method == "walk_forward" else
            "65% train / 15% validation / 20% test, with feature-and-horizon purge"
        ),
        "targetUse": "final_20_percent_scoring_only",
        "results": {},
        "limitations": [
            "Model selection is based only on source-pond validation, never target labels.",
            "The source and target clocks are source-local, not verified UTC timestamps.",
            "Sensor calibration, physical units and pond independence have not been confirmed.",
            "The Kaggle DO column is labeled g/ml; no mg/L conversion is asserted.",
            "A 24-hour seasonal reference and all lag features are observed past inputs, not imputed values.",
            "These previously inspected ponds cannot constitute new blind external field validation.",
            "Research results do not authorize backend forecasting, warnings, or aerator control.",
        ],
    }
    for parameter in FORECAST_PARAMETERS:
        result: dict[str, dict] = {}
        report["results"][parameter] = result
        source_count = len(source.get(parameter, {}))
        target_count = len(target.get(parameter, {}))
        if not source_count or not target_count:
            for horizon in horizons:
                result[str(horizon * 60)] = {
                    "status": "unavailable", "reason": "Missing source or target observations",
                    "sourceObservations": source_count, "targetObservations": target_count,
                }
            continue
        auxiliaries = _shared_auxiliaries(source, target, parameter)
        for horizon in horizons:
            key = str(horizon * 60)
            fallback_reason = None
            fit_ready = False
            # Auxiliary readings are optional. If gaps prevent evaluation, retry
            # with target-only features, rather than disabling a healthy target.
            # This fallback uses *availability*, never held-out target values.
            for feature_auxiliaries in (auxiliaries, ()) if auxiliaries else ((),):
                source_windows = build_horizon_windows(
                    source, parameter, step_seconds=step_seconds,
                    horizon_hours=horizon, auxiliaries=feature_auxiliaries,
                )
                target_windows = build_horizon_windows(
                    target, parameter, step_seconds=step_seconds,
                    horizon_hours=horizon, auxiliaries=feature_auxiliaries,
                )
                try:
                    partitions = purged_horizon_split(source_windows)
                    if selection_method == "walk_forward":
                        folds, final_fit, source_test = expanding_source_folds(source_windows)
                    holdout = target_heldout_indices(target_windows)
                except ValueError as error:
                    reason = str(error)
                    if feature_auxiliaries:
                        fallback_reason = ("Optional auxiliary history excluded too many "
                                           "exact-time windows; target-only features used")
                    continue
                else:
                    fit_ready = True
                    break
            entry = {
                "status": "unavailable",
                "sourceObservations": source_count,
                "targetObservations": target_count,
                "usableSourceWindows": len(source_windows.labels),
                "usableTargetWindows": len(target_windows.labels),
                "auxiliaryParameters": list(feature_auxiliaries),
                "auxiliaryFallbackReason": fallback_reason,
            }
            result[key] = entry
            if not fit_ready:
                entry["reason"] = reason
                continue
            walk_forward_details = None
            if selection_method == "walk_forward":
                source_test = partitions["test"]
                fold_scores = []
                fold_sizes = []
                audited_folds = []
                for fold in folds:
                    fold_models = candidate_estimators()
                    train_indices, validation_indices = fold["train"], fold["validation"]
                    for model in fold_models.values():
                        model.fit(source_windows.features[train_indices],
                                  source_windows.labels[train_indices])
                    metrics = _score_candidates(source_windows, validation_indices, fold_models)
                    fold_scores.append(metrics)
                    fold_sizes.append(len(validation_indices))
                    audited_folds.append({
                        "trainSamples": len(train_indices),
                        "validationSamples": len(validation_indices),
                        "lastTrainTargetTime": int(source_windows.target_times[train_indices[-1]]),
                        "firstValidationFeatureTime": (
                            int(source_windows.origins[validation_indices[0]]) - 24 * 3600
                        ),
                        "lastValidationTargetTime": int(source_windows.target_times[validation_indices[-1]]),
                        "candidateScores": metrics,
                    })
                selected, val_scores, stability = select_from_walk_forward(
                    fold_scores, fold_sizes, minimum_relative_improvement,
                )
                train = final_fit
                validation_count = sum(fold_sizes)
                walk_forward_details = {
                    "folds": audited_folds,
                    "candidateStability": stability,
                    "lastFinalFitTargetTime": int(source_windows.target_times[final_fit[-1]]),
                    "firstSourceTestFeatureTime": int(source_windows.origins[source_test[0]]) - 24 * 3600,
                }
            else:
                train, validation, source_test = (
                    partitions[name] for name in ("train", "validation", "test")
                )
                validation_count = len(validation)
            estimators = candidate_estimators()
            for model in estimators.values():
                model.fit(source_windows.features[train], source_windows.labels[train])
            if selection_method == "single_split":
                val_scores = _score_candidates(source_windows, validation, estimators)
                selected = choose_by_validation(val_scores, minimum_relative_improvement)
            src_test_scores = _score_candidates(source_windows, source_test, estimators)
            target_scores = _score_candidates(target_windows, holdout, estimators)
            baseline = target_scores["persistence"]["mae"]
            entry.update({
                "status": "evaluated_not_deployed",
                "featureNames": list(source_windows.feature_names),
                "samples": {"sourceTrain": len(train), "sourceValidation": validation_count,
                            "sourceTest": len(source_test), "targetHeldout": len(holdout)},
                "sourceValidation": val_scores,
                "selectedOnSourceValidation": selected,
                "sourceTest": src_test_scores,
                "targetHeldout": target_scores,
                "selectedTargetHeldout": target_scores[selected],
                "targetRelativeMaeImprovementPercentVsPersistence": {
                    name: _relative_mae(baseline, target_scores[name]["mae"])
                    for name in CANDIDATE_ORDER
                },
                "targetLabelsUsedForModelSelection": False,
            })
            if walk_forward_details is not None:
                entry["sourceWalkForward"] = walk_forward_details
    return report


def _parse_horizons(raw: str) -> tuple[int, ...]:
    try:
        parsed = tuple(int(chunk.strip()) for chunk in raw.split(","))
    except ValueError as error:
        raise ValueError("Horizons must be comma-separated whole hours") from error
    if not parsed or len(set(parsed)) != len(parsed) or any(h not in SUPPORTED_HOURS for h in parsed):
        raise ValueError("Horizons must be unique values among 1,3,6,12,24")
    return tuple(sorted(parsed))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Nitra research-only direct multi-horizon transfer")
    parser.add_argument("--dataset", choices=("hourly", "kaggle"), required=True)
    parser.add_argument("--source", type=Path, help="Hourly CSV for the source pond")
    parser.add_argument("--target", type=Path, help="Hourly CSV for the target pond")
    parser.add_argument("--input", type=Path, help="Kaggle ZIP with two separate pond CSVs")
    parser.add_argument("--source-member", default="IoTPond3.csv")
    parser.add_argument("--target-member", default="IoTPond4.csv")
    parser.add_argument("--horizons", default="1,3,6,12,24", help="Subset of 1,3,6,12,24 hours")
    parser.add_argument(
        "--selection-method", choices=("single-split", "walk-forward"),
        default="single-split",
        help="Source-only validation: legacy single split or three purged expanding folds",
    )
    parser.add_argument("--output", type=Path, required=True, help="Research-only JSON report")
    args = parser.parse_args(argv)
    try:
        horizons = _parse_horizons(args.horizons)
        if args.dataset == "hourly":
            if args.source is None or args.target is None or args.input is not None:
                raise ValueError("Hourly mode requires --source and --target (no --input)")
            if args.source.resolve() == args.target.resolve():
                raise ValueError("Source and target files must differ")
            source_digest, target_digest = _checksum(args.source), _checksum(args.target)
            source, source_audit = load_monteria(args.source)
            target, target_audit = load_monteria(args.target)
            source_id, target_id, step = str(args.source.resolve()), str(args.target.resolve()), 3600
        else:
            if args.input is None or args.source is not None or args.target is not None:
                raise ValueError("Kaggle mode requires --input (no --source or --target)")
            if args.source_member == args.target_member:
                raise ValueError("Source and target members must differ")
            source_digest = _checksum(args.input, args.source_member)
            target_digest = _checksum(args.input, args.target_member)
            source, source_audit = load_kaggle(args.input, args.source_member)
            target, target_audit = load_kaggle(args.input, args.target_member)
            source_id, target_id, step = args.source_member, args.target_member, 300
        if source_digest == target_digest:
            raise ValueError("Source and target datasets are byte-identical")
        report = evaluate_multi_horizon(
            source, target, source_id=source_id, target_id=target_id,
            step_seconds=step, horizons=horizons,
            selection_method=args.selection_method.replace("-", "_"),
            source_audit=source_audit, target_audit=target_audit,
        )
        report["source"]["sha256"] = source_digest
        report["target"]["sha256"] = target_digest
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for parameter, by_horizon in report["results"].items():
        for horizon_minutes, row in by_horizon.items():
            prefix = f"{parameter} +{int(horizon_minutes) // 60}h"
            if row["status"] != "evaluated_not_deployed":
                print(f"{prefix}: unavailable ({row['reason']})")
            else:
                print(f"{prefix}: selected={row['selectedOnSourceValidation']}; "
                      f"target MAE={row['selectedTargetHeldout']['mae']:.4f}; "
                      f"persistence={row['targetHeldout']['persistence']['mae']:.4f}")
    print(f"Research report: {args.output}")
    print("NOT DEPLOYABLE: source-local timestamps, sensor calibration and units unverified")


if __name__ == "__main__":
    main()
