"""Post-selection source-to-target change diagnostics for offline research.

Source TRAIN observations alone define the large-change cutoff. Target labels
are read only after candidate selection for descriptive held-out scoring.
The diagnostic does not identify sensor faults or approve deployment.
"""

import numpy as np


def _vector(values: np.ndarray, label: str) -> np.ndarray:
    array = np.asarray(values, dtype=float)
    if array.ndim != 1 or len(array) == 0 or not np.all(np.isfinite(array)):
        raise ValueError(f"{label} must be a nonempty finite numeric vector")
    return array


def _summary(values: np.ndarray) -> dict[str, float]:
    return {
        "p10": float(np.percentile(values, 10)),
        "median": float(np.median(values)),
        "p90": float(np.percentile(values, 90)),
    }


def _group(actual: np.ndarray, predicted: np.ndarray, latest: np.ndarray,
           selected: np.ndarray) -> dict:
    count = int(np.count_nonzero(selected))
    if not count:
        return {"samples": 0, "selectedMae": None, "persistenceMae": None,
                "selectedAbsoluteErrorTotal": 0.0}
    return {
        "samples": count,
        "selectedMae": float(np.mean(np.abs(actual[selected] - predicted[selected]))),
        "persistenceMae": float(np.mean(np.abs(actual[selected] - latest[selected]))),
        "selectedAbsoluteErrorTotal": float(np.sum(np.abs(actual[selected] - predicted[selected]))),
    }


def source_target_shift_audit(
    source_training_labels: np.ndarray,
    source_training_latest: np.ndarray,
    target_heldout_labels: np.ndarray,
    target_heldout_latest: np.ndarray,
    selected_target_predictions: np.ndarray,
) -> dict:
    """Audit held-out shift using a cutoff fixed from source TRAIN only.

    `latest` is the observable value at forecast origin. Label-minus-latest
    is a 60-minute change, not a future feature. Quantiles and target labels
    are for assessment only and must not enter model selection.
    """
    source_y = _vector(source_training_labels, "source training labels")
    source_latest = _vector(source_training_latest, "source training latest")
    target_y = _vector(target_heldout_labels, "target heldout labels")
    target_latest = _vector(target_heldout_latest, "target heldout latest")
    predictions = _vector(selected_target_predictions, "selected target predictions")
    if len(source_y) != len(source_latest) or not (
        len(target_y) == len(target_latest) == len(predictions)
    ):
        raise ValueError("Source and target assessment vectors must be aligned")

    source_change = np.abs(source_y - source_latest)
    target_change = np.abs(target_y - target_latest)
    source_threshold = float(np.percentile(source_change, 90))
    label_low = float(np.percentile(source_y, 10))
    label_high = float(np.percentile(source_y, 90))
    outside_source_band = (target_y < label_low) | (target_y > label_high)
    report = {
        "interpretation": "post_selection_shift_diagnostics_only_not_a_sensor_fault_or_deployment_test",
        "sourceReference": "source_train_labels_and_latest_only",
        "targetUse": "target_heldout_labels_for_scoring_only",
        "sourceTrainSamples": len(source_y),
        "targetHeldoutSamples": len(target_y),
        "labelDistribution": {
            "sourceTrain": _summary(source_y),
            "targetHeldout": _summary(target_y),
            "targetOutsideSourceTrainP10P90Fraction": float(np.mean(outside_source_band)),
            "sourceTrainOutsideOwnP10P90Fraction": float(np.mean((source_y < label_low) | (source_y > label_high))),
            "note": "Source units and cross-pond calibration are not independently verified",
        },
        "oneHourAbsoluteChange": {
            "sourceTrain": _summary(source_change),
            "targetHeldout": _summary(target_change),
            "cutoff": source_threshold,
            "cutoffDefinition": "source_train_absolute_60min_change_p90_strictly_greater",
        },
    }
    change = report["oneHourAbsoluteChange"]
    if source_threshold <= 0:
        change.update({
            "status": "unavailable",
            "reason": "Source training P90 change is zero; no informative positive cutoff",
        })
        return report

    source_large = source_change > source_threshold
    target_large = target_change > source_threshold
    error_sum = float(np.sum(np.abs(target_y - predictions)))
    error_in_large = float(np.sum(np.abs(target_y[target_large] - predictions[target_large])))
    change.update({
        "status": "assessed_not_deployed",
        "sourceTrainAboveCutoffFraction": float(np.mean(source_large)),
        "targetHeldoutAboveCutoffFraction": float(np.mean(target_large)),
        "selectedAbsoluteErrorShareAboveCutoff": error_in_large / error_sum if error_sum else None,
        "aboveCutoff": _group(target_y, predictions, target_latest, target_large),
        "atOrBelowCutoff": _group(target_y, predictions, target_latest, ~target_large),
        "caveat": "Change groups depend on future observed labels; they are not live prediction-time flags",
    })
    return report
