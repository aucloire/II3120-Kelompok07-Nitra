"""Explore a dedicated one-hour-ahead DO risk classifier on validation data only.

No test-label scoring, deployment artifact, backend connection or safety claim.
"""

import argparse
import csv
import json
import math
from pathlib import Path

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ai.forecasting.evaluate_warnings import classification_scores, validate_bounds, warning_mask
from ai.forecasting.experiment import (
    PLAUSIBLE_RANGES,
    build_windows,
    load_monteria,
    purged_split,
)
from ai.forecasting.export_research import sha256, time_label
from ai.forecasting.inference import InferenceUnavailable, load_research_model


MIN_TRAIN_EVENTS = 10
MIN_CALIBRATION_EVENTS = 5


def chronological_validation_halves(
    validation: np.ndarray, origins: np.ndarray, targets: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Reserve the later half for assessment; purge any crossing calibration label."""
    if len(validation) < 40:
        raise ValueError("At least 40 validation samples are required")
    midpoint = len(validation) // 2
    assessment = validation[midpoint:]
    calibration = validation[:midpoint]
    calibration = calibration[targets[calibration] < origins[assessment[0]]]
    if min(len(calibration), len(assessment)) < 20:
        raise ValueError("Too few samples after validation boundary purge")
    return calibration, assessment


def budget_cutoff(probabilities: np.ndarray, max_alert_rate: float) -> float:
    """Choose a fixed top-risk quota on calibration, never on assessment/test."""
    scores = np.asarray(probabilities, dtype=float)
    if (
        scores.ndim != 1
        or not len(scores)
        or not np.isfinite(scores).all()
        or not 0 < max_alert_rate <= 0.5
    ):
        raise ValueError("Invalid risk scores or calibration alert budget")
    count = int(math.floor(len(scores) * max_alert_rate))
    if count < 1:
        raise ValueError("Alert budget permits zero calibration alerts")
    # A strictly-greater comparison avoids exceeding the budget when scores tie.
    return float(np.sort(scores)[-count - 1])


def f2_score(confusion: dict) -> float | None:
    """Recall-weighted F2, distinct from regression MAE or event-level recall."""
    tp = confusion["truePositive"]
    fp = confusion["falsePositive"]
    fn = confusion["falseNegative"]
    denominator = 5 * tp + 4 * fn + fp
    return 5 * tp / denominator if denominator else None


def event_episode_scores(
    actual: np.ndarray, predicted: np.ndarray, target_seconds: np.ndarray
) -> dict:
    """Consecutive abnormal hourly targets form one episode, not independent events."""
    truth = np.asarray(actual, dtype=bool)
    flags = np.asarray(predicted, dtype=bool)
    times = np.asarray(target_seconds, dtype=np.int64)
    if (
        truth.ndim != 1
        or truth.shape != flags.shape
        or truth.shape != times.shape
        or (len(times) > 1 and np.any(np.diff(times) <= 0))
    ):
        raise ValueError("Episode evaluation requires aligned increasing hourly timestamps")
    episodes: list[list[int]] = []
    for i, yes in enumerate(truth):
        if not yes:
            continue
        if episodes and i == episodes[-1][-1] + 1 and times[i] - times[i - 1] == 3600:
            episodes[-1].append(i)
        else:
            episodes.append([i])
    episode_count = len(episodes)
    detected = sum(bool(np.any(flags[indices])) for indices in episodes)
    onset_detected = sum(bool(flags[indices[0]]) for indices in episodes)
    false_positive = flags & ~truth
    false_positive_runs = 0
    for i in np.flatnonzero(false_positive):
        if i == 0 or not false_positive[i - 1] or times[i] - times[i - 1] != 3600:
            false_positive_runs += 1
    return {
        "observedEpisodes": episode_count,
        "episodesWithAnyDetectedTarget": detected,
        "missedEpisodes": episode_count - detected,
        "episodeRecall": detected / episode_count if episode_count else None,
        "episodeOnsetsDetected": onset_detected,
        "onsetRecall": onset_detected / episode_count if episode_count else None,
        "falsePositiveTargetHours": int(np.count_nonzero(false_positive)),
        "falsePositiveRuns": false_positive_runs,
        "falsePositiveTargetHoursPer24ObservedHours": (
            24 * int(np.count_nonzero(false_positive)) / len(truth) if len(truth) else None
        ),
    }


def _classifiers() -> dict:
    """Predeclared models; no hyperparameter search against assessment or test."""
    return {
        "balancedLogistic": make_pipeline(
            StandardScaler(),
            LogisticRegression(class_weight="balanced", max_iter=2000, random_state=42),
        ),
        "balancedRandomForest": RandomForestClassifier(
            n_estimators=100,
            max_depth=8,
            min_samples_leaf=8,
            class_weight="balanced_subsample",
            random_state=42,
            n_jobs=1,
        ),
    }


def _evaluation(truth: np.ndarray, predicted: np.ndarray, times: np.ndarray) -> dict:
    result = classification_scores(truth, predicted)
    result["f2"] = f2_score(result)
    result["alertFraction"] = result["predictedWarnings"] / result["samples"] if result["samples"] else None
    result["episodes"] = event_episode_scores(truth, predicted, times)
    return result


def analyze_do_risk(
    source: Path,
    model_dir: Path,
    minimum: float,
    max_alert_rate: float = 0.10,
) -> tuple[dict, list[dict]]:
    """Fit on train, select on early validation, inspect late validation once.

    The original test indices and labels are never used for model selection or
    scoring here. A threshold previously inspected on test is still post-hoc.
    """
    validate_bounds("DO", minimum, None)
    if not 0 < max_alert_rate <= 0.5 or not math.isfinite(max_alert_rate):
        raise ValueError("max_alert_rate must be within (0, 0.5]")
    dataset_hash = sha256(source)
    try:
        manifest = json.loads((model_dir / "manifest.json").read_text(encoding="utf-8"))
        do_entry = manifest["models"]["DO"]
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise InferenceUnavailable("Missing or invalid research manifest") from exc
    if manifest.get("sourceSha256") != dataset_hash or do_entry.get("sourceSha256") != dataset_hash:
        raise InferenceUnavailable("Model/source CSV checksum mismatch")
    model, metadata = load_research_model(model_dir, "DO")
    observations, source_audit = load_monteria(source)
    features, targets, origins, label_times = build_windows(observations["DO"], 3600)
    splits = purged_split(origins, label_times)
    if any(len(splits[key]) != metadata["samples"][key] for key in ("train", "validation", "test")):
        raise InferenceUnavailable("Research split counts do not match the manifest")
    train = splits["train"]
    calibration, assessment = chronological_validation_halves(
        splits["validation"], origins, label_times
    )
    truth = warning_mask(targets, minimum, None)
    counts = {
        name: {
            "samples": len(idx),
            "actualWarningTargets": int(np.count_nonzero(truth[idx])),
            "firstTargetSourceLocal": time_label(label_times[idx[0]]),
            "lastTargetSourceLocal": time_label(label_times[idx[-1]]),
            "observedWarningEpisodes": event_episode_scores(
                truth[idx], np.zeros(len(idx), dtype=bool), label_times[idx]
            )["observedEpisodes"],
        }
        for name, idx in (('train', train), ('calibration', calibration), ('assessment', assessment))
    }
    report: dict = {
        "dataset": "monteria_hourly",
        "sourceSha256": dataset_hash,
        "sourceAudit": source_audit,
        "parameterCode": "DO",
        "scenario": {
            "minimumSourceScale": minimum,
            "horizonMinutes": 60,
            "thresholdSelectionDisclosure": (
                "DO minimum 6.0 was previously inspected on the test set; post-hoc research only"
                if minimum == 6.0
                else "User-specified exploratory bound; not an independently validated safety limit"
            ),
            "maximumCalibrationAlertFraction": max_alert_rate,
            "riskModelOutputsAreUncalibratedScores": True,
            "alertBudgetBasis": "target hours, NOT a field-validated alarm budget",
        },
        "splitProtocol": "original training only; early validation selects; late validation assesses; test unused",
        "sourceTimestampSemantics": "local_unspecified_no_verified_utc_offset",
        "forecastModelVersion": metadata["modelVersion"],
        "counts": counts,
        "researchOnly": True,
        "deploymentEligible": False,
        "liveWarningEligible": False,
        "notes": [
            "No original test labels or scores used by this experiment",
            "DO < 6.0 was post-hoc; altering the scenario after inspecting test/assessment is exploratory",
            "Calibration/model selection and assessment are adjacent, correlated chronological windows",
            "No reliable physical source unit, local timezone, sensor calibration or independent site validation",
            "Optimizing alert recall without limiting false positives can produce alert-on-every-reading models",
            "A 60-minute forecast horizon does not establish measured first-onset warning lead time",
        ],
    }
    if counts["train"]["actualWarningTargets"] < MIN_TRAIN_EVENTS or counts["calibration"]["actualWarningTargets"] < MIN_CALIBRATION_EVENTS:
        report["status"] = "insufficient_warning_examples"
        report["reason"] = (
            f"Need at least {MIN_TRAIN_EVENTS} training and {MIN_CALIBRATION_EVENTS} "
            "calibration warning targets; no warning classifier was trained"
        )
        return report, []

    calibration_truth = truth[calibration]
    assessment_truth = truth[assessment]
    candidates = _classifiers()
    calibration_rows = {}
    for name, classifier in candidates.items():
        classifier.fit(features[train], truth[train])
        probability = np.asarray(classifier.predict_proba(features[calibration])[:, 1], dtype=float)
        cutoff = budget_cutoff(probability, max_alert_rate)
        predicted = probability > cutoff
        calibration_rows[name] = {
            "cutoff": cutoff,
            "confusion": _evaluation(calibration_truth, predicted, label_times[calibration]),
        }
    # Fixed decision rule determined solely by calibration. Tie -> fewer false positives.
    chosen_name = max(
        sorted(calibration_rows),
        key=lambda name: (
            calibration_rows[name]["confusion"]["f2"] or 0.0,
            -calibration_rows[name]["confusion"]["falsePositive"],
        ),
    )
    probability = np.asarray(candidates[chosen_name].predict_proba(features[assessment])[:, 1], dtype=float)
    risk_predicted = probability > calibration_rows[chosen_name]["cutoff"]
    forest_values = np.asarray(model.predict(features[assessment]), dtype=float)
    lower, upper = PLAUSIBLE_RANGES["DO"]
    if not np.isfinite(forest_values).all() or np.any((forest_values < lower) | (forest_values > upper)):
        raise InferenceUnavailable("Invalid regression research predictions on assessment")
    baseline_predictions = {
        "persistence": features[assessment, 0] < minimum,
        "regressionRandomForest": forest_values < minimum,
        "selectedRiskClassifier": risk_predicted,
    }
    report.update(
        {
            "status": "exploratory_validation_only",
            "modelSelection": {
                "criterion": "maximum calibration F2 with fixed calibration warning quota, tie -> fewer FP",
                "candidateCalibrationResults": calibration_rows,
                "selectedClassifier": chosen_name,
                "selectedScoreCutoff": calibration_rows[chosen_name]["cutoff"],
                "scoreIsCalibratedEventProbability": False,
                "classifierHyperparametersArePredeclared": True,
            },
            "lateValidationAssessment": {
                name: _evaluation(assessment_truth, values, label_times[assessment])
                for name, values in baseline_predictions.items()
            },
            "externalValidationRequired": True,
        }
    )
    details = [
        {
            "originSourceLocal": time_label(origins[i]),
            "targetSourceLocal": time_label(label_times[i]),
            "actualSourceScale": float(targets[i]),
            "actualWarning": int(truth[i]),
            "persistenceSourceScale": float(features[i, 0]),
            "regressionForestSourceScale": float(forest_values[j]),
            "uncalibratedRiskScore": float(probability[j]),
            "riskWarning": int(risk_predicted[j]),
        }
        for j, i in enumerate(assessment)
    ]
    return report, details


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline DO risk classification, validation-only research")
    parser.add_argument("--input", type=Path, required=True, help="Original normalized Montería CSV")
    parser.add_argument("--model-dir", type=Path, required=True, help="Trusted local research RF models")
    parser.add_argument("--min", type=float, required=True, dest="minimum", help="Exploratory DO lower bound on source scale")
    parser.add_argument("--max-alert-rate", type=float, default=0.10, help="Max calibration positive fraction (default: 0.10)")
    parser.add_argument("--output", type=Path, required=True, help="Research report JSON")
    parser.add_argument("--details-csv", type=Path, default=None, help="Optional late-validation rows")
    args = parser.parse_args()
    try:
        report, rows = analyze_do_risk(args.input, args.model_dir, args.minimum, args.max_alert_rate)
    except (ValueError, InferenceUnavailable) as exc:
        parser.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if args.details_csv is not None and rows:
        args.details_csv.parent.mkdir(parents=True, exist_ok=True)
        with args.details_csv.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    print(f"DO < {args.minimum}: {report['status']}; train/calibration/assessment events: "
          + "/".join(str(report["counts"][part]["actualWarningTargets"]) for part in ("train", "calibration", "assessment")))
    if report["status"] == "exploratory_validation_only":
        print("Selected on EARLY validation:", report["modelSelection"]["selectedClassifier"])
        for name, metrics in report["lateValidationAssessment"].items():
            print(f"{name}: TP={metrics['truePositive']} FP={metrics['falsePositive']} "
                  f"FN={metrics['falseNegative']} TN={metrics['trueNegative']} "
                  f"precision={metrics['precision']} recall={metrics['recall']}")
    print(f"Research report: {args.output}")
    print("RESEARCH ONLY: previously explored threshold; late validation is not independent field proof")


if __name__ == "__main__":
    main()
