"""Research-only DO forecasting ablation with causal input preprocessing.

Compare additional scikit-learn baselines on the SAME aligned source windows.
5-minute Kaggle observations were already medians over completed buckets in
``experiment.load_kaggle``. Optional 15-minute aggregation changes the label
semantics and MUST NOT be compared as if it predicts the original 5-minute
measurement. No gap interpolation, label smoothing, unit conversion, deployment,
or calls to Nitrá's operational API are performed.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
import sklearn
from sklearn.ensemble import ExtraTreesRegressor, HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ai.forecasting.experiment import HORIZON_SECONDS, load_kaggle, load_monteria, scores
from ai.forecasting.export_research import sha256, time_label
from ai.forecasting.features import feature_vector, from_epoch

PARAMETERS = ("DO", "PH", "TEMPERATURE")
LAGS = (*range(8), 12, 24)
CANDIDATES = (
    "persistence", "ridge_recent", "ridge_median", "ridge_context",
    "histgb_recent", "histgb_median", "histgb_context", "extra_context",
)
MIN_IMPROVEMENT = 0.05
SCHEMA_VERSION = "nitra-do-preprocessing-ablation-v1"


def aggregate_completed_buckets(source: dict[str, dict[int, float]], *, input_step: int,
                                bins: int) -> dict[str, dict[int, float]]:
    """Trailing median of complete *past and current* bins, never future bins.

    Each output point is labelled by its END timestamp. Missing component bins
    make the aggregate unavailable; never create fabricated values.
    """
    if input_step != 300 or bins not in (1, 3):
        raise ValueError("Only complete 5- or 15-minute Kaggle aggregates supported")
    if bins == 1:
        return {p: dict(source[p]) for p in PARAMETERS}
    window = input_step * bins
    result = {}
    for parameter in PARAMETERS:
        observed = source[parameter]
        result[parameter] = {
            end: float(np.median([observed[end - offset * input_step]
                                  for offset in range(bins)]))
            for end in sorted(observed)
            if end % window == 0 and all(end - offset * input_step in observed
                                         for offset in range(bins))
        }
    return result


def _constant_runs(values: dict[int, float], step: int) -> dict[int, int]:
    """At each point, length of the exact constant run seen *so far* only."""
    previous = None
    result = {}
    length = 0
    for timestamp, value in sorted(values.items()):
        if previous and timestamp - previous[0] == step and value == previous[1]:
            length += 1
        else:
            length = 1
        result[timestamp] = length
        previous = (timestamp, value)
    return result


def build_ablation_windows(source: dict[str, dict[int, float]], step_seconds: int) -> dict:
    """Use identical observations/labels for all candidates and only past features.

    Six recent points, causal three-point median features, longer
    history offsets (12 and 24 cadence steps), and current pH/temperature
    are computed at the origin. The label is untouched DO at origin + 60 min.
    """
    if step_seconds not in (300, 900, 3600):
        raise ValueError("Cadence must be 5, 15 or 60 minutes")
    if set(PARAMETERS) - source.keys():
        raise ValueError("DO, PH and TEMPERATURE are required")
    fields = ("recent", "median", "context")
    features = {key: [] for key in fields}
    origins, targets, labels, flags = [], [], [], []
    runs = _constant_runs(source["DO"], step_seconds)
    # A 180-minute exact flatline is a suspicion, NOT a diagnosed sensor fault.
    min_run = 180 * 60 // step_seconds + 1
    for origin in sorted(source["DO"]):
        target = origin + HORIZON_SECONDS
        if target not in source["DO"]:
            continue
        history = {
            parameter: {offset: source[parameter].get(origin - step_seconds * offset)
                        for offset in LAGS}
            for parameter in PARAMETERS
        }
        if any(value is None or not math.isfinite(value)
               for values in history.values() for value in values.values()):
            continue
        raw = [history["DO"][i] for i in range(6)]
        median = [float(np.median([history["DO"][i + j] for j in range(3)]))
                  for i in range(6)]
        origin_local = from_epoch(origin)
        raw_features = feature_vector(raw, origin_local)
        median_features = feature_vector(median, origin_local)
        context_features = np.concatenate([
            raw_features,
            np.asarray([
                history["DO"][12], history["DO"][24],
                history["DO"][0] - history["DO"][12],
                history["PH"][0], history["TEMPERATURE"][0],
                history["PH"][12], history["TEMPERATURE"][12],
            ], dtype=float),
        ])
        features["recent"].append(raw_features)
        features["median"].append(median_features)
        features["context"].append(context_features)
        origins.append(origin)
        targets.append(target)
        labels.append(source["DO"][target])  # IMPORTANT: never smooth future labels.
        flags.append(runs[origin] >= min_run)
    return {
        **{key: np.asarray(features[key], dtype=float).reshape(len(labels), -1)
           if labels else np.empty((0, 18 if key == "context" else 11)) for key in fields},
        "y": np.asarray(labels, dtype=float),
        "origins": np.asarray(origins, dtype=np.int64),
        "targets": np.asarray(targets, dtype=np.int64),
        "inputFlatlineFlag": np.asarray(flags, dtype=bool),
        "historySpanMinutes": 24 * step_seconds // 60,
    }


def _split(windows: dict, step_seconds: int) -> dict[str, np.ndarray]:
    """Chronological 65/15/20 split; purge labels overlapping next feature range."""
    origins, targets = windows["origins"], windows["targets"]
    n = len(origins)
    if n < 100:
        raise ValueError("At least 100 aligned source windows required")
    train_end, val_end = int(n * 0.65), int(n * 0.80)
    earliest_val_feature = origins[train_end] - 24 * step_seconds
    earliest_test_feature = origins[val_end] - 24 * step_seconds
    train = np.where(targets[:train_end] < earliest_val_feature)[0]
    val = np.where(targets[train_end:val_end] < earliest_test_feature)[0] + train_end
    test = np.arange(val_end, n)
    if min(map(len, (train, val, test))) < 20:
        raise ValueError("Insufficient splits after purging for long-lag features")
    return {"train": train, "validation": val, "test": test}


def _models() -> dict:
    return {
        "ridge_recent": make_pipeline(StandardScaler(), Ridge(alpha=10.0)),
        "ridge_median": make_pipeline(StandardScaler(), Ridge(alpha=10.0)),
        "ridge_context": make_pipeline(StandardScaler(), Ridge(alpha=10.0)),
        "histgb_recent": HistGradientBoostingRegressor(
            max_iter=100, learning_rate=0.05, max_leaf_nodes=15,
            min_samples_leaf=30, l2_regularization=10.0, random_state=42,
            early_stopping=False),
        "histgb_median": HistGradientBoostingRegressor(
            max_iter=100, learning_rate=0.05, max_leaf_nodes=15,
            min_samples_leaf=30, l2_regularization=10.0, random_state=42,
            early_stopping=False),
        "histgb_context": HistGradientBoostingRegressor(
            max_iter=100, learning_rate=0.05, max_leaf_nodes=15,
            min_samples_leaf=30, l2_regularization=10.0, random_state=42,
            early_stopping=False),
        "extra_context": ExtraTreesRegressor(
            n_estimators=64, max_depth=12, min_samples_leaf=5,
            random_state=42, n_jobs=1),
    }


def _field(name: str) -> str:
    if name.endswith("_context"):
        return "context"
    if name.endswith("_median"):
        return "median"
    return "recent"


def _predict(name: str, windows: dict, indices: np.ndarray, models: dict) -> np.ndarray:
    if name == "persistence":
        raw = windows["recent"][indices, 0]
    else:
        raw = models[name].predict(windows[_field(name)][indices])
    return np.clip(np.asarray(raw, dtype=float), 0, 40)


def _select(validation: dict[str, dict], segments: list[dict[str, dict]],
            minimum: float = MIN_IMPROVEMENT) -> str:
    """Require an improvement over persistence in BOTH validation subperiods.

    A single early/late regime should not justify replacing the robust baseline.
    Test labels and the target pond are never involved in selection.
    """
    if set(validation) != set(CANDIDATES) or len(segments) != 2 or any(
        set(segment) != set(CANDIDATES) for segment in segments
    ):
        raise ValueError("Incomplete chronological validation scores")
    reference = validation["persistence"]["mae"]
    if reference <= 0:
        return "persistence"
    eligible = [
        name for name in CANDIDATES[1:]
        if validation[name]["mae"] <= (1 - minimum) * reference
        and all(segment["persistence"]["mae"] > 0 and
                segment[name]["mae"] <= (1 - minimum) * segment["persistence"]["mae"]
                for segment in segments)
    ]
    return min(eligible, key=lambda name: (validation[name]["mae"], CANDIDATES.index(name))) \
        if eligible else "persistence"


def _low_do_metrics(actual: np.ndarray, predicted: np.ndarray, cutoff: float) -> dict:
    """Exploratory binary confusion matrix only; not a safety threshold."""
    truth = actual < cutoff
    flagged = predicted < cutoff
    tp = int(np.count_nonzero(truth & flagged))
    fp = int(np.count_nonzero(~truth & flagged))
    fn = int(np.count_nonzero(truth & ~flagged))
    tn = int(np.count_nonzero(~truth & ~flagged))
    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "thresholdSourceScale": cutoff,
        "biologicallyVerified": False,
    }


def _metrics(windows: dict, indices: np.ndarray, chosen: str, models: dict,
             *, low_do_cutoff: float | None = None) -> dict:
    truth = windows["y"][indices]
    baseline = _predict("persistence", windows, indices, models)
    selected = _predict(chosen, windows, indices, models)
    metrics = {"samples": len(indices), "persistence": scores(truth, baseline), "selected": scores(truth, selected)}
    if low_do_cutoff is not None:
        metrics["exploratoryLowDO"] = {
            "persistence": _low_do_metrics(truth, baseline, low_do_cutoff),
            "selected": _low_do_metrics(truth, selected, low_do_cutoff),
        }
    eligible = indices[~windows["inputFlatlineFlag"][indices]]
    metrics["inputFlatlineGate"] = {
        "eligibleSamples": len(eligible),
        "coverageFraction": len(eligible) / len(indices) if len(indices) else None,
        "persistence": scores(windows["y"][eligible], _predict("persistence", windows, eligible, models))
            if len(eligible) else None,
        "selected": scores(windows["y"][eligible], _predict(chosen, windows, eligible, models))
            if len(eligible) else None,
        "note": "Eligibility uses past/current source DO only; excluded cases remain in full-test metrics",
    }
    return metrics


def evaluate(source: dict[str, dict[int, float]], step: int, *,
             transfer: dict[str, dict[int, float]] | None = None,
             low_do_cutoff: float | None = None) -> dict:
    """Programmatic selection uses validation only; scores are exploratory.

    Earlier model/validation design iterations examined the same datasets' test
    behavior. A fresh, independent holdout is required for confirmation.
    """
    if low_do_cutoff is not None and not 0 < low_do_cutoff < 40:
        raise ValueError("low_do_cutoff must be strictly between 0 and 40")
    windows = build_ablation_windows(source, step)
    split = _split(windows, step)
    trained = _models()
    for name, model in trained.items():
        model.fit(windows[_field(name)][split["train"]], windows["y"][split["train"]])
    validation = {
        name: scores(windows["y"][split["validation"]],
                     _predict(name, windows, split["validation"], trained))
        for name in CANDIDATES
    }
    # Two disjoint chronological blocks inside validation: a simple regime
    # stability check. This does NOT use held-out test or target pond results.
    validation_indices = split["validation"]
    half = len(validation_indices) // 2
    segments = [
        {name: scores(windows["y"][indices], _predict(name, windows, indices, trained))
         for name in CANDIDATES}
        for indices in (validation_indices[:half], validation_indices[half:])
    ]
    chosen = _select(validation, segments)
    report = {
        "schemaVersion": SCHEMA_VERSION,
        "selectedByValidationOnly": chosen,
        "selectionRule": "minimum 5% MAE improvement vs persistence in full validation AND both chronological validation halves; otherwise persistence",
        "candidateList": list(CANDIDATES),
        "sourceIntervalMinutes": step // 60,
        "historySpanMinutes": windows["historySpanMinutes"],
        "forecastHorizonMinutes": 60,
        "featureInputOnlyPastAndPresent": True,
        "gapFillingPerformed": False,
        "targetDOLabelSmoothed": False,
        "split": {key: len(indices) for key, indices in split.items()},
        "usableWindows": len(windows["y"]),
        "firstHeldoutOriginSourceLocal": time_label(int(windows["origins"][split["test"][0]])),
        "validation": validation,
        "validationChronologicalHalves": segments,
        "heldoutTest": _metrics(windows, split["test"], chosen, trained,
                                low_do_cutoff=low_do_cutoff),
        "researchOnly": True,
        "evaluationPurpose": "exploratory_not_confirmatory",
        "freshIndependentHoldoutRequired": True,
        "predictionStatus": "unavailable",
        "deploymentEligible": False,
        "unitVerified": False,
        "sourceTimezoneVerified": False,
        "note": "No sensor calibration, no live AI service, no downstream alerts or control",
    }
    if transfer is not None:
        target_windows = build_ablation_windows(transfer, step)
        target_split = _split(target_windows, step)
        report["independentPondTransfer"] = {
            "modelRefittedOnTarget": False,
            "modelSelectedUsingTarget": False,
            "targetTestOnly": True,
            "results": _metrics(target_windows, target_split["test"], chosen, trained,
                                low_do_cutoff=low_do_cutoff),
        }
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Research-only DO preprocessing/model ablation")
    parser.add_argument("--dataset", required=True, choices=("monteria", "kaggle"))
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--pond-file", default="IoTPond3.csv", choices=("IoTPond3.csv", "IoTPond4.csv"))
    parser.add_argument("--target-pond-file", choices=("IoTPond3.csv", "IoTPond4.csv"))
    parser.add_argument("--aggregate-minutes", type=int, choices=(5, 15, 60))
    parser.add_argument("--low-do-cutoff", type=float,
                        help="Exploratory source-scale numeric cutoff; NOT a verified biological limit")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    if not args.input.is_file():
        parser.error("Input file does not exist")
    if args.dataset == "monteria":
        if args.target_pond_file or args.aggregate_minutes not in (None, 60):
            parser.error("Montería is hourly; cross-pond/5-15min aggregation not supported")
        cadence = 3600
        observations, audit = load_monteria(args.input)
        target = None
    else:
        if args.target_pond_file == args.pond_file:
            parser.error("Target pond must differ from source pond")
        if args.aggregate_minutes not in (None, 5, 15):
            parser.error("Kaggle supports only completed 5- or 15-minute buckets")
        bin_count = 3 if args.aggregate_minutes == 15 else 1
        cadence = 300 * bin_count
        raw, audit = load_kaggle(args.input, args.pond_file)
        observations = aggregate_completed_buckets(raw, input_step=300, bins=bin_count)
        if args.target_pond_file:
            target_raw, _ = load_kaggle(args.input, args.target_pond_file)
            target = aggregate_completed_buckets(target_raw, input_step=300, bins=bin_count)
        else:
            target = None
    try:
        report = evaluate(observations, cadence, transfer=target,
                          low_do_cutoff=args.low_do_cutoff)
    except ValueError as exc:
        print(f"DO ABLATION UNAVAILABLE: {exc}", file=sys.stderr)
        return 1
    report.update({
        "dataset": args.dataset,
        "sourcePondFile": args.pond_file if args.dataset == "kaggle" else None,
        "targetPondFile": args.target_pond_file,
        "sourceSha256": sha256(args.input),
        "sourceAudit": audit,
        "labelSemantics": (
            "median_of_completed_15_minute_source_buckets_at_target_time"
            if args.dataset == "kaggle" and cadence == 900 else
            "median_of_completed_5_minute_source_bucket_at_target_time"
            if args.dataset == "kaggle" else
            "original_hourly_source_value_at_target_time"
        ),
        "comparisonCaveat": "DO NOT directly compare MAE across aggregation cadences or different ponds",
        "runtime": {"python": sys.version.split()[0], "numpy": np.__version__, "scikitLearn": sklearn.__version__},
    })
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    scores_ = report["heldoutTest"]
    print(f"DO {args.dataset} {cadence // 60}min: selected={report['selectedByValidationOnly']}; "
          f"test MAE persistence={scores_['persistence']['mae']:.4f}, "
          f"selected={scores_['selected']['mae']:.4f}")
    print(f"Research report: {args.output}")
    print("RESEARCH ONLY: source units, timezone, and deployment compatibility unverified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
