"""Offline warning-classification diagnostics on an untouched chronological test split."""

import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np

from ai.forecasting.experiment import (
    PLAUSIBLE_RANGES,
    build_windows,
    load_monteria,
    purged_split,
    scores,
)
from ai.forecasting.export_research import sha256, time_label
from ai.forecasting.inference import InferenceUnavailable, load_research_model


def validate_bounds(parameter: str, minimum: float | None, maximum: float | None) -> None:
    if parameter not in PLAUSIBLE_RANGES:
        raise ValueError("Only DO, PH, and TEMPERATURE have research models")
    if minimum is None and maximum is None:
        raise ValueError("Specify --min and/or --max")
    lower, upper = PLAUSIBLE_RANGES[parameter]
    for bound in (minimum, maximum):
        if bound is not None and (not math.isfinite(bound) or not lower <= bound <= upper):
            raise ValueError("Warning thresholds must be finite and within plausible ranges")
    if minimum is not None and maximum is not None and minimum > maximum:
        raise ValueError("Minimum threshold cannot exceed maximum threshold")


def warning_mask(
    values: np.ndarray, minimum: float | None, maximum: float | None
) -> np.ndarray:
    """Mirror the backend threshold semantics: strictly outside bounds is warning."""
    values = np.asarray(values, dtype=float)
    warning = np.zeros(values.shape, dtype=bool)
    if minimum is not None:
        warning |= values < minimum
    if maximum is not None:
        warning |= values > maximum
    return warning


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def classification_scores(actual: np.ndarray, predicted: np.ndarray) -> dict:
    """Return null for undefined metrics rather than disguising missing classes as 0 or 1."""
    truth = np.asarray(actual, dtype=bool)
    forecast = np.asarray(predicted, dtype=bool)
    if truth.ndim != 1 or truth.shape != forecast.shape:
        raise ValueError("Warning labels must be one-dimensional and aligned")
    tp = int(np.count_nonzero(truth & forecast))
    fp = int(np.count_nonzero(~truth & forecast))
    tn = int(np.count_nonzero(~truth & ~forecast))
    fn = int(np.count_nonzero(truth & ~forecast))
    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    specificity = _ratio(tn, tn + fp)
    f1 = _ratio(2 * tp, 2 * tp + fp + fn)
    return {
        "samples": len(truth),
        "actualWarnings": tp + fn,
        "predictedWarnings": tp + fp,
        "truePositive": tp,
        "falsePositive": fp,
        "trueNegative": tn,
        "falseNegative": fn,
        "precision": precision,
        "recall": recall,
        "specificity": specificity,
        "falsePositiveRate": _ratio(fp, tn + fp),
        "falseNegativeRate": _ratio(fn, tp + fn),
        "f1": f1,
    }


def _plausible_predictions(values: np.ndarray, parameter: str) -> np.ndarray:
    lower, upper = PLAUSIBLE_RANGES[parameter]
    return np.isfinite(values) & (values >= lower) & (values <= upper)


def evaluate(
    source: Path,
    model_dir: Path,
    parameter: str,
    minimum: float | None,
    maximum: float | None,
) -> tuple[dict, list[dict]]:
    """Compare two models on identical eligible samples; preserve missing-output counts."""
    validate_bounds(parameter, minimum, maximum)
    source_hash = sha256(source)
    manifest_path = model_dir / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        entry = manifest["models"][parameter]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise InferenceUnavailable("Missing or invalid research model manifest") from exc
    if manifest.get("sourceSha256") != source_hash or entry.get("sourceSha256") != source_hash:
        raise InferenceUnavailable("Dataset checksum differs from research model training source")
    model, metadata = load_research_model(model_dir, parameter)
    observations, source_audit = load_monteria(source)
    features, target, origins, label_times = build_windows(observations[parameter], 3600)
    indices = purged_split(origins, label_times)["test"]
    if len(indices) != metadata["samples"]["test"]:
        raise InferenceUnavailable("Test sample count differs from research manifest")
    observed = target[indices]
    baseline = features[indices, 0]
    forest = np.asarray(model.predict(features[indices]), dtype=float)
    if forest.shape != observed.shape:
        raise InferenceUnavailable("Model prediction shape does not match test labels")

    valid_persistence = _plausible_predictions(baseline, parameter)
    valid_forest = _plausible_predictions(forest, parameter)
    shared = valid_persistence & valid_forest
    truth_warning = warning_mask(observed, minimum, maximum)
    persistence_warning = warning_mask(baseline, minimum, maximum)
    forest_warning = warning_mask(forest, minimum, maximum)
    count = int(np.count_nonzero(shared))
    paired = {
        "persistence": classification_scores(truth_warning[shared], persistence_warning[shared]),
        "randomForest": classification_scores(truth_warning[shared], forest_warning[shared]),
    }
    regression = {
        "persistence": scores(observed[shared], baseline[shared]) if count else None,
        "randomForest": scores(observed[shared], forest[shared]) if count else None,
    }
    report = {
        "dataset": "monteria_hourly",
        "sourceSha256": source_hash,
        "sourceTimestampSemantics": "local_unspecified_no_verified_utc_offset",
        "parameterCode": parameter,
        "threshold": {"min": minimum, "max": maximum, "sourceScaleOnly": True},
        "horizonMinutes": 60,
        "modelVersion": metadata["modelVersion"],
        "split": "original chronological test set, purged at train/validation boundaries",
        "testSamples": len(indices),
        "actualWarningsAllTest": int(np.count_nonzero(truth_warning)),
        "firstTestTargetSourceLocal": time_label(label_times[indices[0]]),
        "lastTestTargetSourceLocal": time_label(label_times[indices[-1]]),
        "sourceAudit": source_audit,
        "coverage": {
            "pairedEvaluatedSamples": count,
            "pairedFraction": _ratio(count, len(indices)),
            "invalidForestPredictions": int(np.count_nonzero(~valid_forest)),
            "invalidPersistencePredictions": int(np.count_nonzero(~valid_persistence)),
            "actualWarningsWithoutPairedPrediction": int(np.count_nonzero(truth_warning & ~shared)),
        },
        "warningClassification": paired,
        "regressionOnPairedSamples": regression,
        "researchOnly": True,
        "deploymentEligible": False,
        "alertStatus": "not_validated_for_early_warning",
        "limitations": [
            "Test threshold(s) are user-defined research scenarios, not certified safe water limits",
            "No physical units or timezone verified; source numeric scale only",
            "Zero observed warnings means recall/FNR are undefined, not proof of safety",
            "Overlapping rolling windows produce correlated observations; metrics are descriptive",
            "60-minute forecast horizon is not an observed alert lead-time measurement",
            "Only one source/site; not independently validated on a Nitrá pond or sensor",
        ],
    }
    detail_rows = []
    for i in range(len(indices)):
        detail_rows.append(
            {
                "originSourceLocal": time_label(origins[indices[i]]),
                "targetSourceLocal": time_label(label_times[indices[i]]),
                "actualSourceScale": float(observed[i]),
                "persistenceSourceScale": float(baseline[i]),
                "randomForestSourceScale": float(forest[i]) if valid_forest[i] else "",
                "actualWarning": int(truth_warning[i]),
                "persistenceWarning": int(persistence_warning[i]) if valid_persistence[i] else "",
                "randomForestWarning": int(forest_warning[i]) if valid_forest[i] else "",
                "pairedEligible": int(shared[i]),
            }
        )
    return report, detail_rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Research-only 60-minute threshold warning evaluation")
    parser.add_argument("--input", type=Path, required=True, help="Original normalized Montería CSV")
    parser.add_argument("--model-dir", type=Path, required=True, help="Trusted locally exported models")
    parser.add_argument("--parameter", choices=["DO", "PH", "TEMPERATURE"], required=True)
    parser.add_argument("--min", type=float, default=None, dest="minimum")
    parser.add_argument("--max", type=float, default=None, dest="maximum")
    parser.add_argument("--output", type=Path, required=True, help="JSON report (ignored artifact dir)")
    parser.add_argument("--details-csv", type=Path, default=None, help="Optional auditable test rows")
    args = parser.parse_args()
    try:
        report, detail = evaluate(args.input, args.model_dir, args.parameter, args.minimum, args.maximum)
    except (InferenceUnavailable, ValueError) as exc:
        parser.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.details_csv is not None:
        args.details_csv.parent.mkdir(parents=True, exist_ok=True)
        with args.details_csv.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(detail[0]))
            writer.writeheader()
            writer.writerows(detail)
    print(f"{args.parameter}: {report['actualWarningsAllTest']} actual warnings / {report['testSamples']} test targets")
    for name, info in report["warningClassification"].items():
        print(
            f"{name}: TP={info['truePositive']} FP={info['falsePositive']} "
            f"FN={info['falseNegative']} TN={info['trueNegative']} "
            f"precision={info['precision']} recall={info['recall']}"
        )
    print(f"Research report: {args.output}")
    print("RESEARCH ONLY: no claim of operational early-warning accuracy or safety")


if __name__ == "__main__":
    main()
