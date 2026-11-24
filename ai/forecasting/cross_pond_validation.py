"""Offline cross-pond transfer diagnostics; NEVER a verified live warning model.

The two Kaggle files have unverified DO units and possible sensor flatlining.
Train on source train; use source validation for choices; assess target test
without fitting, threshold calibration, or parameter tuning on target rows.
"""

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import sklearn
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor

from ai.forecasting.early_warning_research import budget_cutoff, f2_score
from ai.forecasting.evaluate_warnings import classification_scores, validate_bounds
from ai.forecasting.experiment import (
    PARAMETERS,
    build_windows,
    load_kaggle,
    purged_split,
    scores,
)
from ai.forecasting.export_research import sha256, time_label

POND_FILES = ("IoTPond3.csv", "IoTPond4.csv")
STEP_SECONDS = 300
FLATLINE_MIN_BUCKETS = 36  # 3 hours, a flag for inspection rather than evidence of sensor failure
MIN_POSITIVE_EXAMPLES = 10


def flatline_summary(values: dict[int, float]) -> dict:
    """Count exact repeated values on consecutive five-minute buckets."""
    ordered = sorted(values.items())
    if not ordered:
        return {"buckets": 0, "flatlineBuckets": 0, "fraction": None, "longestRunBuckets": 0}
    top_value, top_count = Counter(value for _, value in ordered).most_common(1)[0]
    suspicious = 0
    largest = 0
    largest_first = None
    largest_value = None
    start_time, previous_time, previous_value = ordered[0][0], ordered[0][0], ordered[0][1]
    length = 1

    def account_run(first: int, value: float, n: int) -> None:
        nonlocal suspicious, largest, largest_first, largest_value
        if n >= FLATLINE_MIN_BUCKETS:
            suspicious += n
        if n > largest:
            largest = n
            largest_first = first
            largest_value = value

    for current_time, current_value in ordered[1:]:
        if current_time - previous_time == STEP_SECONDS and current_value == previous_value:
            length += 1
        else:
            account_run(start_time, previous_value, length)
            start_time, length = current_time, 1
        previous_time, previous_value = current_time, current_value
    account_run(start_time, previous_value, length)
    return {
        "buckets": len(ordered),
        "mostCommonValue": float(top_value),
        "mostCommonValueBuckets": top_count,
        "mostCommonValueFraction": top_count / len(ordered),
        "flatlineBuckets": suspicious,
        "fraction": suspicious / len(ordered),
        "longestRunBuckets": largest,
        "longestRunHours": largest * STEP_SECONDS / 3600,
        "longestRunStartSourceLocal": time_label(largest_first),
        "longestRunSourceValue": float(largest_value),
        "flagThresholdConsecutiveBuckets": FLATLINE_MIN_BUCKETS,
        "interpretation": "suspected_exact_value_flatline_not_a_confirmed_sensor_fault",
    }


def identical_triplets(a: dict, b: dict) -> dict:
    """A basic check against accidentally treating copied records as two ponds."""
    common = set.intersection(
        *(set(a[p]) & set(b[p]) for p in PARAMETERS)
    )
    identical = sum(
        all(a[p][t] == b[p][t] for p in PARAMETERS)
        for t in common
    )
    return {
        "sharedFiveMinuteTimestamps": len(common),
        "identicalThreeParameterVectors": identical,
        "identicalFraction": identical / len(common) if common else None,
        "conclusion": "No exact copied triples found" if not identical else "Shared triples require source review",
    }


def episode_metrics(truth: np.ndarray, predicted: np.ndarray, timestamps: np.ndarray) -> dict:
    """Count contiguous abnormal five-minute targets as episodes, without bridging gaps."""
    truth = np.asarray(truth, dtype=bool)
    predicted = np.asarray(predicted, dtype=bool)
    timestamps = np.asarray(timestamps, dtype=np.int64)
    if truth.ndim != 1 or truth.shape != predicted.shape or truth.shape != timestamps.shape:
        raise ValueError("Episode arrays must be aligned vectors")
    if len(timestamps) > 1 and np.any(np.diff(timestamps) <= 0):
        raise ValueError("Episode target times must strictly increase")
    starts = [
        i for i in range(len(truth)) if truth[i] and (
            i == 0 or not truth[i - 1] or timestamps[i] - timestamps[i - 1] != STEP_SECONDS
        )
    ]
    ends = [
        i for i in range(len(truth)) if truth[i] and (
            i == len(truth) - 1 or not truth[i + 1] or timestamps[i + 1] - timestamps[i] != STEP_SECONDS
        )
    ]
    detected = sum(bool(np.any(predicted[first:last + 1])) for first, last in zip(starts, ends))
    false_alarms = (~truth) & predicted
    runs = sum(
        bool(false_alarms[i]) and (
            i == 0 or not false_alarms[i - 1] or timestamps[i] - timestamps[i - 1] != STEP_SECONDS
        )
        for i in range(len(truth))
    )
    return {
        "episodes": len(starts),
        "episodesDetected": detected,
        "episodeRecall": detected / len(starts) if starts else None,
        "onsetsDetected": sum(bool(predicted[first]) for first in starts),
        "falsePositiveRuns": runs,
        "falsePositiveBucketsPer24ObservedHours": (
            288 * int(np.count_nonzero(false_alarms)) / len(truth) if len(truth) else None
        ),
        "observedTargetMinutes": int(len(truth) * STEP_SECONDS / 60),
        "warningLeadTimeMinutes": None,
    }


def alert_scores(actual: np.ndarray, predicted: np.ndarray, times: np.ndarray) -> dict:
    result = classification_scores(actual, predicted)
    result["f2"] = f2_score(result)
    result["episodes"] = episode_metrics(actual, predicted, times)
    return result


def load_pond(source: Path, member: str) -> dict:
    data, source_stats = load_kaggle(source, member)
    windows = {}
    for code in PARAMETERS:
        x, y, origin, target = build_windows(data[code], STEP_SECONDS)
        split = purged_split(origin, target)
        windows[code] = {"x": x, "y": y, "origin": origin, "target": target, "split": split}
    return {
        "data": data,
        "audit": {
            **source_stats,
            "dataFile": member,
            "parameterBuckets": {p: len(data[p]) for p in PARAMETERS},
            "usableWindows": {p: len(windows[p]["y"]) for p in PARAMETERS},
            "splitSamples": {p: {s: len(windows[p]["split"][s]) for s in ("train", "validation", "test")} for p in PARAMETERS},
            "flatlineByParameter": {p: flatline_summary(data[p]) for p in PARAMETERS},
        },
        "windows": windows,
    }


def selected_regressor(persistence_validation_mae: float, forest_validation_mae: float) -> str:
    """Source validation only; tie breaks toward the simpler persistence baseline."""
    return "randomForest" if forest_validation_mae < persistence_validation_mae else "persistence"


def transfer_regression(source: dict, target: dict, parameter: str) -> tuple[dict, RandomForestRegressor]:
    a = source["windows"][parameter]
    b = target["windows"][parameter]
    train, val = a["split"]["train"], a["split"]["validation"]
    holdout = b["split"]["test"]
    source_test = a["split"]["test"]
    regressor = RandomForestRegressor(
        n_estimators=80, max_depth=12, min_samples_leaf=3, random_state=42, n_jobs=1
    )
    regressor.fit(a["x"][train], a["y"][train])
    src = {
        "persistence": scores(a["y"][val], a["x"][val, 0]),
        "randomForest": scores(a["y"][val], regressor.predict(a["x"][val])),
    }
    dst = {
        "persistence": scores(b["y"][holdout], b["x"][holdout, 0]),
        "randomForest": scores(b["y"][holdout], regressor.predict(b["x"][holdout])),
    }
    within = {
        "persistence": scores(a["y"][source_test], a["x"][source_test, 0]),
        "randomForest": scores(a["y"][source_test], regressor.predict(a["x"][source_test])),
    }
    return ({
        "sourceTrainSamples": len(train),
        "sourceValidationSamples": len(val),
        "targetHeldoutSamples": len(holdout),
        "sourceValidation": src,
        "sourceHeldoutDiagnostic": within,
        "selectedOnSourceValidation": selected_regressor(src["persistence"]["mae"], src["randomForest"]["mae"]),
        "targetHeldout": dst,
        "testSelectedModelUsedForScoringOnly": True,
    }, regressor)


def transfer_risk(source: dict, target: dict, regressor: RandomForestRegressor,
                  minimum: float, max_alert_fraction: float) -> dict:
    a, b = source["windows"]["DO"], target["windows"]["DO"]
    train, val, holdout = a["split"]["train"], a["split"]["validation"], b["split"]["test"]
    train_truth = a["y"][train] < minimum
    val_truth = a["y"][val] < minimum
    dst_truth = b["y"][holdout] < minimum
    report = {
        "minimumSourceScale": minimum,
        "maximumSourceValidationWarningFraction": max_alert_fraction,
        "trainEvents": int(np.count_nonzero(train_truth)),
        "sourceValidationEvents": int(np.count_nonzero(val_truth)),
        "targetHeldoutEvents": int(np.count_nonzero(dst_truth)),
        "targetHeldoutActualWarningFraction": float(np.mean(dst_truth)),
        "riskScoresAreNotCalibratedProbabilities": True,
    }
    predictions = {
        "persistence": b["x"][holdout, 0] < minimum,
        "regressionRandomForest": regressor.predict(b["x"][holdout]) < minimum,
    }
    # Not enough positive/negative examples -> do not train a risk classifier.
    if (np.count_nonzero(train_truth) < MIN_POSITIVE_EXAMPLES or
        np.count_nonzero(~train_truth) < MIN_POSITIVE_EXAMPLES or
        np.count_nonzero(val_truth) < MIN_POSITIVE_EXAMPLES):
        report["status"] = "insufficient_source_warning_examples"
    else:
        model = RandomForestClassifier(
            n_estimators=100, max_depth=8, min_samples_leaf=8,
            class_weight="balanced_subsample", random_state=42, n_jobs=1
        )
        model.fit(a["x"][train], train_truth)
        cutoff = budget_cutoff(model.predict_proba(a["x"][val])[:, 1], max_alert_fraction)
        predictions["fixedRiskClassifier"] = model.predict_proba(b["x"][holdout])[:, 1] > cutoff
        report["status"] = "exploratory_cross_pond_transfer"
        report["sourceValidationScoreCutoff"] = cutoff
        report["sourceValidationWarningFraction"] = float(np.mean(model.predict_proba(a["x"][val])[:, 1] > cutoff))
    report["heldoutScenarios"] = {
        name: alert_scores(dst_truth, flags, b["target"][holdout])
        for name, flags in predictions.items()
    }
    return report


def run_cross_pond(source: Path, minimum: float = 4.0, max_alert_fraction: float = 0.10) -> dict:
    """Predeclared fixed protocol, no adaptation to held-out target data."""
    validate_bounds("DO", minimum, None)
    if not math.isfinite(max_alert_fraction) or not 0 < max_alert_fraction <= 0.5:
        raise ValueError("max_alert_fraction must be within (0, .5]")
    ponds = {name: load_pond(source, name) for name in POND_FILES}
    overlap = identical_triplets(ponds[POND_FILES[0]]["data"], ponds[POND_FILES[1]]["data"])
    if overlap["identicalFraction"] is not None and overlap["identicalFraction"] > 0.01:
        raise ValueError("Pond data may be duplicated; refusing external validation")
    report = {
        "sourceZipSha256": sha256(source),
        "researchOnly": True,
        "deploymentEligible": False,
        "externalFieldValidationAchieved": False,
        "runtime": {"python": sys.version.split()[0], "numpy": np.__version__, "scikitLearn": sklearn.__version__},
        "protocol": {
            "horizonMinutes": 60,
            "sensorBucketMinutes": 5,
            "sourceTrainValidationTest": "65/15/20 chronological, purge boundaries",
            "sourceTraining": "train split of source pond only",
            "sourceModelSelection": "source validation MAE; tie => persistence",
            "sourceRiskCalibration": "source validation, fixed risk warning quota",
            "assessment": "other pond's previously held-out last 20%; no fit or selection on target",
            "riskThresholdSourceScale": minimum,
            "flatlineFlag": "exactly equal values across >=36 consecutive five-minute buckets",
        },
        "pondAudit": {name: ponds[name]["audit"] for name in POND_FILES},
        "matchingTimestampAudit": overlap,
        "transfer": {},
        "limitations": [
            "DO is labelled g/ml; no physical unit verification. DO threshold is exploratory source scale only.",
            "This is independent pond transfer, not independent instrument calibration or external species/region proof.",
            "Pond3 DO has unusually long exact-value plateaus; apparent persistence accuracy may be misleading.",
            "No target-pond rows are used for model fitting, source validation choice or cutoff calibration.",
            "Target held-out data and DO warning thresholds were previously explored in project research; results are diagnostic, NOT a pristine blind validation.",
            "Source-local CET/CEST labels lack verified UTC provenance; no live integration.",
            "A five-minute aggregation does not prove sensor measurements are valid or free of flatlining.",
            "Target timestamps can overlap source timestamps; only exact triple-copy checking is performed.",
        ],
    }
    for src, dst in ((POND_FILES[0], POND_FILES[1]), (POND_FILES[1], POND_FILES[0])):
        details = {"regression": {}}
        trained_regressor = None
        for parameter in PARAMETERS:
            result, regressor = transfer_regression(ponds[src], ponds[dst], parameter)
            details["regression"][parameter] = result
            if parameter == "DO":
                trained_regressor = regressor
        details["riskDO"] = transfer_risk(ponds[src], ponds[dst], trained_regressor, minimum, max_alert_fraction)
        report["transfer"][f"{Path(src).stem}_to_{Path(dst).stem}"] = details
    return report


def _json_numpy_scalar(value: object) -> int | float | bool:
    """Serialize numerical results without writing NumPy-specific JSON objects."""
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(f"Unsupported report value: {type(value).__name__}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Nitrá offline cross-pond validation diagnostics")
    parser.add_argument("--input", required=True, type=Path, help="Raw Kaggle aquaponics ZIP")
    parser.add_argument("--output", required=True, type=Path, help="JSON report")
    parser.add_argument("--min", type=float, default=4.0, help="Exploratory DO source-scale lower threshold")
    parser.add_argument("--max-alert-fraction", type=float, default=0.10, help="Source-validation alert fraction limit")
    args = parser.parse_args()
    try:
        report = run_cross_pond(args.input, args.min, args.max_alert_fraction)
    except (ValueError, OSError, KeyError) as error:
        parser.error(str(error))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, indent=2, ensure_ascii=False, default=_json_numpy_scalar) + "\n",
        encoding="utf-8",
    )
    print("Pond audit:")
    for name, info in report["pondAudit"].items():
        print(f"  {name}: rows={info['rawRows']}, date-only excluded={info['excludedDateOnlyGrowthRows']}, "
              f"DO flatline fraction={info['flatlineByParameter']['DO']['fraction']:.1%}")
    for direction, stats in report["transfer"].items():
        print(direction)
        for parameter, item in stats["regression"].items():
            print(f"  {parameter}: selected={item['selectedOnSourceValidation']}; "
                  f"holdout MAE persistence={item['targetHeldout']['persistence']['mae']:.4f}, "
                  f"RF={item['targetHeldout']['randomForest']['mae']:.4f}")
        for model, metrics in stats["riskDO"]["heldoutScenarios"].items():
            print(f"  Risk {model}: TP={metrics['truePositive']} FP={metrics['falsePositive']} "
                  f"FN={metrics['falseNegative']} recall={metrics['recall']}")
    print(f"Research report: {args.output}")
    print("RESEARCH ONLY: unverified DO unit, suspected sensor flatline, no deployment")


if __name__ == "__main__":
    main()
