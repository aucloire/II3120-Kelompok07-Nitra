"""Offline DO forecasting benchmark: validation-only selection, untouched test.

Research only. Source-local timestamps and physical units of external datasets
are not independently verified. Never connect this module to live predictions.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ai.forecasting.experiment import (
    HORIZON_SECONDS,
    load_kaggle,
    load_monteria,
    purged_split,
    scores,
)
from ai.forecasting.export_research import sha256, time_label
from ai.forecasting.features import FEATURE_COUNT, feature_vector, from_epoch

SCHEMA_VERSION = "nitra-do-benchmark-v1"
MULTI_SCHEMA = "nitra-do-history6-ph6-temperature6-time-v1"
STEP_BY_DATASET = {"monteria": 3600, "kaggle": 300}
CANDIDATES = ("persistence", "damped_trend", "ridge_do", "ridge_multi", "forest_do", "forest_multi")
MIN_VALIDATION_IMPROVEMENT = 0.05
LOWER_DO, UPPER_DO = 0.0, 40.0  # engineering screening, source-scale (not safety limits)


def build_do_windows(observations: dict[str, dict[int, float]], step_seconds: int) -> dict:
    """Same observations/targets for every candidate; no target-time features.

    Require all three source-scale input parameters at each of the six offsets.
    Skip gaps; never interpolate or mix sensor sources/ponds.
    """
    if step_seconds not in (300, 3600):
        raise ValueError("Only actual five-minute or hourly source intervals are supported")
    if any(param not in observations for param in ("DO", "PH", "TEMPERATURE")):
        raise ValueError("DO, PH and TEMPERATURE must all be present in the research source")
    origins, targets, labels, x_do, x_multi = [], [], [], [], []
    for origin in sorted(observations["DO"]):
        target = origin + HORIZON_SECONDS
        if target not in observations["DO"]:
            continue
        histories = {
            code: [observations[code].get(origin - step_seconds * offset) for offset in range(6)]
            for code in ("DO", "PH", "TEMPERATURE")
        }
        if any(value is None for values in histories.values() for value in values):
            continue
        if not all(math.isfinite(value) for values in histories.values() for value in values):
            continue
        # Latest first: shared feature encoder also used by existing research models.
        base = feature_vector(histories["DO"], from_epoch(origin))
        extended = np.concatenate([base, histories["PH"], histories["TEMPERATURE"]])
        x_do.append(base)
        x_multi.append(extended)
        labels.append(observations["DO"][target])
        origins.append(origin)
        targets.append(target)
    return {
        "do": np.asarray(x_do, dtype=float).reshape(-1, FEATURE_COUNT),
        "multi": np.asarray(x_multi, dtype=float).reshape(-1, FEATURE_COUNT + 12),
        "y": np.asarray(labels, dtype=float),
        "origins": np.asarray(origins, dtype=np.int64),
        "targets": np.asarray(targets, dtype=np.int64),
    }


def predictions_for(name: str, windows: dict, indices: np.ndarray, fitted: dict) -> np.ndarray:
    if name not in CANDIDATES:
        raise ValueError("Unknown candidate")
    base = windows["do"][indices]
    if name == "persistence":
        prediction = base[:, 0]
    elif name == "damped_trend":
        # A deliberately simple, capped baseline; NOT a physically verified forecast.
        prediction = base[:, 0] + 0.5 * (base[:, 0] - base[:, 1]) * (HORIZON_SECONDS / fitted["step"])
    else:
        inputs = windows["multi"] if name.endswith("_multi") else windows["do"]
        prediction = fitted[name].predict(inputs[indices])
    return np.clip(np.asarray(prediction, dtype=float), LOWER_DO, UPPER_DO)


def _candidate_models() -> dict:
    return {
        "ridge_do": make_pipeline(StandardScaler(), Ridge(alpha=10.0)),
        "ridge_multi": make_pipeline(StandardScaler(), Ridge(alpha=10.0)),
        "forest_do": RandomForestRegressor(n_estimators=80, max_depth=12, min_samples_leaf=3,
                                           random_state=42, n_jobs=1),
        "forest_multi": RandomForestRegressor(n_estimators=80, max_depth=12, min_samples_leaf=3,
                                              random_state=42, n_jobs=1),
    }


def fit_candidates(windows: dict, train: np.ndarray, step_seconds: int) -> dict:
    """Fit all candidates exclusively on training observations."""
    if not len(train):
        raise ValueError("No train samples")
    trained = {"step": step_seconds}
    for name, model in _candidate_models().items():
        x = windows["multi"] if name.endswith("_multi") else windows["do"]
        model.fit(x[train], windows["y"][train])
        trained[name] = model
    return trained


def select_candidate(validation_mae: dict[str, float], min_improvement: float = MIN_VALIDATION_IMPROVEMENT) -> str:
    """Never inspect test labels when choosing the candidate; tie -> persistence."""
    if not (0 <= min_improvement < 1):
        raise ValueError("Invalid validation improvement margin")
    if set(validation_mae) != set(CANDIDATES):
        raise ValueError("Incomplete candidate validation")
    if any(not math.isfinite(score) or score < 0 for score in validation_mae.values()):
        raise ValueError("Invalid validation MAE")
    reference = validation_mae["persistence"]
    if reference <= 0:
        return "persistence"
    ordered = sorted(CANDIDATES[1:], key=lambda name: (validation_mae[name], CANDIDATES.index(name)))
    selected = ordered[0]
    return selected if validation_mae[selected] <= (1 - min_improvement) * reference else "persistence"


def low_do_diagnostics(actual: np.ndarray, predicted: np.ndarray, times: np.ndarray, *,
                       cutoff: float, step_seconds: int) -> dict:
    """Exploratory source-scale classification; cutoff must be user supplied."""
    if not 0 < cutoff < 40:
        raise ValueError("low_do_cutoff must be in (0, 40) on the original source scale")
    true = np.asarray(actual) < cutoff
    flagged = np.asarray(predicted) < cutoff
    times = np.asarray(times, dtype=np.int64)
    if true.shape != flagged.shape or true.shape != times.shape:
        raise ValueError("Mismatched classification vectors")
    if len(times) > 1 and np.any(np.diff(times) <= 0):
        raise ValueError("Classification targets must be ordered and unique")
    tp = int(np.count_nonzero(true & flagged))
    fp = int(np.count_nonzero(~true & flagged))
    fn = int(np.count_nonzero(true & ~flagged))
    tn = int(np.count_nonzero(~true & ~flagged))
    starts = [i for i, present in enumerate(true) if present and
              (i == 0 or not true[i - 1] or times[i] - times[i - 1] != step_seconds)]
    ends = [i for i, present in enumerate(true) if present and
            (i == len(true) - 1 or not true[i + 1] or times[i + 1] - times[i] != step_seconds)]
    detected = sum(bool(np.any(flagged[start:end + 1])) for start, end in zip(starts, ends))
    return {
        "cutoffSourceScale": cutoff,
        "thresholdIsBiologicallyVerified": False,
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "episodes": len(starts),
        "episodesDetected": detected,
        "episodeRecall": detected / len(starts) if starts else None,
        "warningLeadTimeMinutes": None,
    }



def source_flatline_screen(values: dict[int, float], step_seconds: int) -> dict:
    """Flag long exact repeats; never claim a diagnosed sensor fault.

    Three hours of perfectly unchanged consecutive measurements is suspicious,
    but can also reflect rounding, saturation, or stable water conditions.
    """
    if step_seconds not in (300, 3600):
        raise ValueError("Unsupported cadence for flatline screening")
    ordered = sorted(values.items())
    if not ordered:
        return {"buckets": 0, "longestConstantRunMinutes": 0,
                "suspectedFlatlineBuckets": 0, "suspectedFlatlineFraction": None,
                "interpretation": "no_observations"}
    longest, affected = 0, 0
    previous_timestamp, previous_value = ordered[0]
    run_length = 1

    def account(length: int) -> tuple[int, int]:
        # Duration is the span between readings, not number of readings * step.
        return ((length - 1) * step_seconds // 60,
                length if (length - 1) * step_seconds >= 3 * 3600 else 0)

    for timestamp, value in ordered[1:]:
        if timestamp - previous_timestamp == step_seconds and value == previous_value:
            run_length += 1
        else:
            span, count = account(run_length)
            longest = max(longest, span)
            affected += count
            run_length = 1
        previous_timestamp, previous_value = timestamp, value
    span, count = account(run_length)
    longest = max(longest, span)
    affected += count
    return {
        "buckets": len(ordered),
        "longestConstantRunMinutes": longest,
        "suspectedFlatlineBuckets": affected,
        "suspectedFlatlineFraction": affected / len(ordered),
        "interpretation": "screening_only_not_a_confirmed_sensor_fault",
    }


def evaluate_do(
    source: dict[str, dict[int, float]], step_seconds: int, *,
    low_do_cutoff: float | None = None,
    target: dict[str, dict[int, float]] | None = None,
) -> tuple[dict, dict]:
    """Validation-only selection; test and target pond strictly for evaluation.

    Returns JSON-safe report and research context (models and test windows),
    never an operational prediction.
    """
    if low_do_cutoff is not None and not 0 < low_do_cutoff < 40:
        raise ValueError("Exploratory low DO cutoff must be between 0 and 40")
    windows = build_do_windows(source, step_seconds)
    split = purged_split(windows["origins"], windows["targets"])
    trained = fit_candidates(windows, split["train"], step_seconds)
    validation = {
        name: scores(windows["y"][split["validation"]],
                     predictions_for(name, windows, split["validation"], trained))
        for name in CANDIDATES
    }
    chosen = select_candidate({name: item["mae"] for name, item in validation.items()})
    test_indices = split["test"]
    truth = windows["y"][test_indices]
    selected_prediction = predictions_for(chosen, windows, test_indices, trained)
    baseline_prediction = predictions_for("persistence", windows, test_indices, trained)
    test = {
        "persistence": scores(truth, baseline_prediction),
        "selected": scores(truth, selected_prediction),
    }
    if low_do_cutoff is not None:
        test["exploratoryLowDO"] = {
            "persistence": low_do_diagnostics(truth, baseline_prediction, windows["targets"][test_indices],
                                               cutoff=low_do_cutoff, step_seconds=step_seconds),
            "selected": low_do_diagnostics(truth, selected_prediction, windows["targets"][test_indices],
                                            cutoff=low_do_cutoff, step_seconds=step_seconds),
        }
    reference_mae = test["persistence"]["mae"]
    report = {
        "schemaVersion": SCHEMA_VERSION,
        "sourceIntervalMinutes": step_seconds // 60,
        "horizonMinutes": 60,
        "alignedInputParameters": ["DO", "PH", "TEMPERATURE"],
        "inputPointsPerParameter": 6,
        "featureSchemas": {"do": "nitra-history6-time-v1", "multi": MULTI_SCHEMA},
        "observations": {p: len(source[p]) for p in ("DO", "PH", "TEMPERATURE")},
        "sourceDOFlatlineScreen": source_flatline_screen(source["DO"], step_seconds),
        "usableAlignedWindows": len(windows["y"]),
        "split": {name: int(len(indices)) for name, indices in split.items()},
        "purgedBoundary": "train labels end before validation starts; validation labels end before test starts",
        "firstTestOriginSourceLocal": time_label(int(windows["origins"][test_indices][0])),
        "selectionMetric": "validation MAE; minimum relative improvement vs persistence = 5%",
        "selected": chosen,
        "modelSelectedForDeployment": False,
        "validation": validation,
        "test": test,
        "testMaeImprovementPercent": (100 * (reference_mae - test["selected"]["mae"]) / reference_mae)
        if reference_mae > 0 else None,
        "testPreviewSourceScale": [
            {"originSourceLocal": time_label(int(origin)), "targetSourceLocal": time_label(int(target_at)),
             "actual": round(float(actual), 5), "persistence": round(float(base), 5),
             "selectedForecast": round(float(predicted), 5)}
            for origin, target_at, actual, base, predicted in zip(
                windows["origins"][test_indices][-12:], windows["targets"][test_indices][-12:],
                truth[-12:], baseline_prediction[-12:], selected_prediction[-12:]
            )
        ],
        "researchOnly": True,
        "predictionStatus": "unavailable",
        "deploymentEligible": False,
        "deploymentBlockers": [
            "SOURCE_UNIT_UNVERIFIED", "SOURCE_TIMEZONE_UNVERIFIED",
            "INDEPENDENT_FIELD_VALIDATION_MISSING", "SENSOR_CALIBRATION_UNVERIFIED",
        ],
        "warning": "All results are source-scale offline diagnostics, NOT live pond DO values or alerts",
    }
    if target is not None:
        transfer_windows = build_do_windows(target, step_seconds)
        transfer_split = purged_split(transfer_windows["origins"], transfer_windows["targets"])
        transfer_indices = transfer_split["test"]  # target never used for training or selection
        transfer_truth = transfer_windows["y"][transfer_indices]
        transfer_baseline = predictions_for("persistence", transfer_windows, transfer_indices, trained)
        transfer_selected = predictions_for(chosen, transfer_windows, transfer_indices, trained)
        transfer_metrics = {
            "persistence": scores(transfer_truth, transfer_baseline),
            "selected": scores(transfer_truth, transfer_selected),
        }
        report["crossPondTransfer"] = {
            "targetTestOnly": True,
            "targetWindows": int(len(transfer_indices)),
            "targetDOFlatlineScreen": source_flatline_screen(target["DO"], step_seconds),
            "noFittingOrSelectionOnTarget": True,
            "test": transfer_metrics,
            "selectedBeatsPersistenceOnTarget": transfer_metrics["selected"]["mae"] < transfer_metrics["persistence"]["mae"],
        }
        if low_do_cutoff is not None:
            report["crossPondTransfer"]["exploratoryLowDO"] = {
                "persistence": low_do_diagnostics(transfer_truth, transfer_baseline,
                                                   transfer_windows["targets"][transfer_indices],
                                                   cutoff=low_do_cutoff, step_seconds=step_seconds),
                "selected": low_do_diagnostics(transfer_truth, transfer_selected,
                                                transfer_windows["targets"][transfer_indices],
                                                cutoff=low_do_cutoff, step_seconds=step_seconds),
            }
    return report, {"model": trained.get(chosen), "candidate": chosen, "step": step_seconds}


def export_research_candidate(output_dir: Path, report: dict, context: dict, *, source_sha256: str) -> dict:
    """Optional research handoff. Never overwrites the existing Montería manifest."""
    selected = context["candidate"]
    if selected not in ("ridge_do", "ridge_multi", "forest_do", "forest_multi"):
        return {"status": "not_exported_baseline_selected"}
    safe_version = f"do-{selected}-{context['step']//60}min-{source_sha256[:12]}-research-v1"
    output_dir.mkdir(parents=True, exist_ok=True)
    artifact = output_dir / f"{safe_version}.joblib"
    # Research artifacts use pickle: open only when generated/trusted locally.
    joblib.dump({"model": context["model"], "status": "research_only_not_integrated",
                 "featureSchemaVersion": ("nitra-history6-time-v1" if selected.endswith("_do") else MULTI_SCHEMA),
                 "parameterCode": "DO", "sourceIntervalMinutes": context["step"] // 60,
                 "horizonMinutes": 60, "deploymentEligible": False}, artifact, compress=3)
    manifest = {
        "status": "research_only_not_integrated",
        "modelVersion": safe_version,
        "parameterCode": "DO",
        "featureSchemaVersion": "nitra-history6-time-v1" if selected.endswith("_do") else MULTI_SCHEMA,
        "artifactFile": artifact.name,
        "artifactSha256": sha256(artifact),
        "datasetSha256": source_sha256,
        "candidate": selected,
        "validation": report["validation"][selected],
        "sourceIntervalMinutes": context["step"] // 60,
        "horizonMinutes": 60,
        "sourceUnitsVerified": False,
        "sourceTimezoneVerified": False,
        "researchOnly": True,
        "predictionStatus": "unavailable",
        "deploymentEligible": False,
        "compatibleWithOperationalInference": False,
    }
    (output_dir / f"{safe_version}-manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return {"status": "research_artifact_created", "modelFile": artifact.name,
            "manifestFile": f"{safe_version}-manifest.json"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Nitrá offline DO improvement: never deploys or sends predictions")
    parser.add_argument("--dataset", choices=tuple(STEP_BY_DATASET), required=True)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--pond-file", default="IoTPond3.csv")
    parser.add_argument("--target-pond-file", choices=("IoTPond3.csv", "IoTPond4.csv"))
    parser.add_argument("--low-do-cutoff", type=float, help="Exploratory SOURCE-SCALE scenario only, not a safety threshold")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--export-research-model", action="store_true")
    args = parser.parse_args(argv)
    if not args.input.is_file():
        parser.error("Source dataset file does not exist")
    if args.target_pond_file is not None and args.dataset != "kaggle":
        parser.error("Cross-pond transfer is only supported with Kaggle source files")
    if args.target_pond_file == args.pond_file:
        parser.error("Source and target pond must differ")
    try:
        if args.dataset == "monteria":
            source, audit = load_monteria(args.input)
            target = None
        else:
            source, audit = load_kaggle(args.input, args.pond_file)
            target = load_kaggle(args.input, args.target_pond_file)[0] if args.target_pond_file else None
        report, context = evaluate_do(source, STEP_BY_DATASET[args.dataset],
                                      low_do_cutoff=args.low_do_cutoff, target=target)
    except (ValueError, KeyError, OSError, RuntimeError) as exc:
        print(f"DO BENCHMARK UNAVAILABLE: {exc}", file=sys.stderr)
        return 1
    report.update({
        "dataset": args.dataset,
        "sourceFile": args.pond_file if args.dataset == "kaggle" else "Monteria normalized hourly CSV",
        "targetPond": args.target_pond_file,
        "sourceSha256": sha256(args.input),
        "sourceAudit": audit,
        "runtime": {"python": sys.version.split()[0], "numpy": np.__version__, "scikitLearn": sklearn.__version__},
        "reportedUnits": "UNVERIFIED original source scale, DO NOT label as mg/L",
    })
    if args.export_research_model:
        report["researchArtifact"] = export_research_candidate(
            args.output.parent / "do-research-candidates", report, context, source_sha256=report["sourceSha256"]
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"DO {args.dataset}: selected by validation = {report['selected']}")
    uplift = report["testMaeImprovementPercent"]
    improvement_label = f"{uplift:.2f}%" if uplift is not None else "undefined_zero_baseline_error"
    print(f"  test MAE persistence={report['test']['persistence']['mae']:.4f}; "
          f"selected={report['test']['selected']['mae']:.4f}; "
          f"improvement={improvement_label}")
    if "crossPondTransfer" in report:
        print(f"  independent target pond: beats persistence = "
              f"{report['crossPondTransfer']['selectedBeatsPersistenceOnTarget']}")
    print(f"Research report: {args.output}")
    print("NOT DEPLOYABLE: physical units, timestamps, calibration and real-pond validity unverified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
