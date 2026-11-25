"""Research-only DO training sensitivity to past-detectable constant readings.

This is a controlled *training* comparison of fixed estimators, not a new
model-selection strategy. The same unfiltered source test and target holdout
windows are scored in both arms. Target labels never change fitting or rules.
"""

import argparse
import json
import math
from pathlib import Path

import numpy as np

from ai.forecasting.constant_run_audit import SCHEMA_VERSION as RUN_SCHEMA
from ai.forecasting.experiment import load_kaggle, load_monteria, scores
from ai.forecasting.horizon_features import (
    SUPPORTED_HOURS, SUPPORTED_STEPS, build_horizon_windows, target_heldout_indices,
)
from ai.forecasting.horizon_models import CANDIDATE_ORDER, candidate_estimators
from ai.forecasting.multi_horizon import SCHEMA_VERSION as EXPERIMENT_SCHEMA
from ai.forecasting.transfer_validation import _checksum
from ai.forecasting.walk_forward_selection import expanding_source_folds

SCHEMA_VERSION = "nitra-do-training-quality-sensitivity-v1"
MINIMUM_TRAIN_SAMPLES = 20


def past_constant_origins(
    observed: dict[int, float], *, step_seconds: int, minimum_minutes: int,
) -> set[int]:
    """Flag an origin only after enough identical past, on-grid observations.

    Count the current observation as one bucket. Missing buckets, a changed
    value, or an off-grid timestamp break the streak; no future value is read.
    Exact equality is intentional and does not diagnose sensor malfunction.
    """
    if type(step_seconds) is not int or step_seconds not in SUPPORTED_STEPS:
        raise ValueError("Unsupported cadence")
    if (type(minimum_minutes) is not int or minimum_minutes <= 0
            or minimum_minutes * 60 % step_seconds):
        raise ValueError("Minimum duration must be a positive cadence multiple")
    required = minimum_minutes * 60 // step_seconds
    flagged: set[int] = set()
    prior_time: int | None = None
    prior_value: float | None = None
    run_length = 0
    if any(type(t) is not int or not isinstance(v, (int, float))
           or isinstance(v, bool) or not math.isfinite(float(v))
           for t, v in observed.items()):
        raise ValueError("Observations must have integer timestamps and finite numeric values")
    for timestamp in sorted(observed):
        value = observed[timestamp]
        if timestamp % step_seconds:
            prior_time, prior_value, run_length = None, None, 0
            continue
        run_length = (run_length + 1 if prior_time is not None
                      and timestamp - prior_time == step_seconds
                      and value == prior_value else 1)
        if run_length >= required:
            flagged.add(timestamp)
        prior_time, prior_value = timestamp, float(value)
    return flagged


def _fit_models(windows, indices: np.ndarray) -> dict:
    models = candidate_estimators()
    for model in models.values():
        model.fit(windows.features[indices], windows.labels[indices])
    return models


def _predictions(windows, indices: np.ndarray, models: dict) -> dict[str, np.ndarray]:
    return {
        "persistence": windows.persistence[indices],
        "seasonalNaive": windows.seasonal_naive[indices],
        **{name: model.predict(windows.features[indices]) for name, model in models.items()},
    }


def _metrics(labels: np.ndarray, predictions: dict[str, np.ndarray]) -> dict:
    return {name: scores(labels, np.asarray(predictions[name], dtype=float))
            for name in CANDIDATE_ORDER}


def _assert_matches_report(recomputed: dict, recorded: dict, name: str) -> None:
    if not isinstance(recorded, dict) or set(recomputed) != set(recorded):
        raise ValueError(f"{name}: candidate names mismatch; regenerate experiment")
    for candidate in CANDIDATE_ORDER:
        for metric in ("mae", "rmse"):
            expected = recorded[candidate].get(metric)
            measured = recomputed[candidate][metric]
            if (not isinstance(expected, (float, int)) or isinstance(expected, bool)
                    or not math.isfinite(expected)
                    or not math.isclose(measured, expected, rel_tol=1e-7, abs_tol=1e-9)):
                raise ValueError(f"{name}: {candidate} {metric} differs; regenerate experiment "
                                 "with identical code, libraries and dataset")


def _match_audit_side(run_audit: dict, pond: dict) -> str:
    candidates = [side for side in ("source", "target")
                  if run_audit.get("provenance", {}).get(side, {}).get("pondId") == pond.get("pondId")
                  and run_audit["provenance"][side].get("sha256") == pond.get("sha256")]
    if len(candidates) != 1:
        raise ValueError("Constant-run audit pond identity or SHA256 mismatch")
    return candidates[0]


def evaluate_do_training_sensitivity(
    source: dict[str, dict[int, float]], target: dict[str, dict[int, float]],
    *, experiment: dict, run_audit: dict, step_seconds: int,
) -> dict:
    """Refit fixed candidates with/without flagged source *training* origins.

    Never remove records from validation, source test, or target holdout.
    Candidate selection remains exactly as recorded in the original experiment.
    """
    if (experiment.get("schemaVersion") != EXPERIMENT_SCHEMA
            or experiment.get("researchOnly") is not True
            or experiment.get("deploymentEligible") is not False
            or experiment.get("selection", {}).get("method") != "walk_forward"
            or experiment.get("selection", {}).get("basedOn") != "source_validation_only"):
        raise ValueError("A research-only walk-forward multi-horizon experiment is required")
    if (run_audit.get("schemaVersion") != RUN_SCHEMA
            or run_audit.get("researchOnly") is not True
            or run_audit.get("deploymentEligible") is not False):
        raise ValueError("A research-only constant-run audit is required")
    if (step_seconds not in SUPPORTED_STEPS
            or experiment.get("historyIntervalMinutes") != step_seconds // 60):
        raise ValueError("Experiment cadence mismatch")
    minutes = run_audit.get("minimumConstantRunMinutes")
    if (type(minutes) is not int or minutes != 180 or minutes * 60 % step_seconds):
        raise ValueError("This comparison requires the pre-specified 180-minute constant-run audit")
    if (experiment.get("source", {}).get("pondId") == experiment.get("target", {}).get("pondId")
            or experiment.get("source", {}).get("sha256") == experiment.get("target", {}).get("sha256")):
        raise ValueError("Source and target must be different datasets")
    src_side = _match_audit_side(run_audit, experiment["source"])
    tgt_side = _match_audit_side(run_audit, experiment["target"])
    if src_side == tgt_side:
        raise ValueError("Source and target resolve to the same audit member")
    source_flags = past_constant_origins(source.get("DO", {}), step_seconds=step_seconds,
                                         minimum_minutes=minutes)
    target_flags = past_constant_origins(target.get("DO", {}), step_seconds=step_seconds,
                                         minimum_minutes=minutes)
    for side, flagged, data in ((src_side, source_flags, source), (tgt_side, target_flags, target)):
        audit_row = run_audit.get("results", {}).get(side, {}).get("DO", {})
        if (audit_row.get("pastOnlyFlaggedOrigins") != len(flagged)
                or audit_row.get("observedBuckets") != len(data.get("DO", {}))):
            raise ValueError("Constant-run audit DO counts no longer match observed data")
    horizon_minutes = experiment.get("horizonsMinutes")
    if (not isinstance(horizon_minutes, list) or not horizon_minutes
            or len(horizon_minutes) != len(set(horizon_minutes))
            or any(type(h) is not int or h // 60 not in SUPPORTED_HOURS
                   or h % 60 for h in horizon_minutes)):
        raise ValueError("Experiment horizons invalid")
    results = {}
    for minute in horizon_minutes:
        key = str(minute)
        entry = experiment.get("results", {}).get("DO", {}).get(key)
        if not isinstance(entry, dict):
            raise ValueError(f"{key}: missing DO experiment result")
        if entry.get("status") != "evaluated_not_deployed":
            results[key] = {"status": "unavailable", "reason": entry.get("reason", "No DO evaluation")}
            continue
        if (entry.get("targetLabelsUsedForModelSelection") is not False
                or entry.get("selectedOnSourceValidation") not in CANDIDATE_ORDER):
            raise ValueError(f"{key}: invalid source-only selection record")
        aux = tuple(entry.get("auxiliaryParameters", ()))
        src = build_horizon_windows(source, "DO", step_seconds=step_seconds,
                                    horizon_hours=minute // 60, auxiliaries=aux)
        tgt = build_horizon_windows(target, "DO", step_seconds=step_seconds,
                                    horizon_hours=minute // 60, auxiliaries=aux)
        if (list(src.feature_names) != entry.get("featureNames")
                or entry.get("usableSourceWindows") != len(src.labels)
                or entry.get("usableTargetWindows") != len(tgt.labels)):
            raise ValueError(f"{key}: feature schema or usable windows changed")
        _, final_fit, source_test = expanding_source_folds(src)
        target_holdout = target_heldout_indices(tgt)
        expected_samples = entry.get("samples", {})
        if (expected_samples.get("sourceTrain") != len(final_fit)
                or expected_samples.get("sourceTest") != len(source_test)
                or expected_samples.get("targetHeldout") != len(target_holdout)):
            raise ValueError(f"{key}: source or target split counts changed")
        flag_array = np.array([int(t) in source_flags for t in src.origins[final_fit]], dtype=bool)
        masked_fit = final_fit[~flag_array]
        control_models = _fit_models(src, final_fit)
        control_src = _metrics(src.labels[source_test], _predictions(src, source_test, control_models))
        control_tgt_preds = _predictions(tgt, target_holdout, control_models)
        control_tgt = _metrics(tgt.labels[target_holdout], control_tgt_preds)
        _assert_matches_report(control_src, entry.get("sourceTest"), f"{key} sourceTest")
        _assert_matches_report(control_tgt, entry.get("targetHeldout"), f"{key} targetHeldout")
        if len(masked_fit) < MINIMUM_TRAIN_SAMPLES:
            results[key] = {
                "status": "masked_training_unavailable", "reason": "Fewer than 20 source training windows remain",
                "sourceTrainAll": len(final_fit), "sourceTrainExcluded": int(flag_array.sum()),
                "sourceTrainRetained": len(masked_fit),
            }
            continue
        masked_models = control_models if not np.any(flag_array) else _fit_models(src, masked_fit)
        masked_src = _metrics(src.labels[source_test], _predictions(src, source_test, masked_models))
        masked_tgt_preds = _predictions(tgt, target_holdout, masked_models)
        masked_tgt = _metrics(tgt.labels[target_holdout], masked_tgt_preds)
        target_is_flagged = np.array([int(t) in target_flags for t in tgt.origins[target_holdout]])
        strata = {}
        for label, selector in (("flagged", target_is_flagged), ("unflagged", ~target_is_flagged)):
            indices = np.flatnonzero(selector)
            strata[label] = {
                "samples": len(indices),
                "candidateMae": {
                    name: {
                        "unfilteredTrain": scores(tgt.labels[target_holdout][indices], control_tgt_preds[name][indices])["mae"],
                        "maskedTrain": scores(tgt.labels[target_holdout][indices], masked_tgt_preds[name][indices])["mae"],
                    }
                    for name in CANDIDATE_ORDER
                } if len(indices) else None,
            }
        results[key] = {
            "status": "research_comparison_only",
            "fixedSourceSelectedCandidate": entry["selectedOnSourceValidation"],
            "sourceTrainAll": len(final_fit),
            "sourceTrainExcluded": int(flag_array.sum()),
            "sourceTrainRetained": len(masked_fit),
            "sourceTrainExcludedFraction": float(flag_array.mean()),
            "sourceTestSamplesUnchanged": len(source_test),
            "targetHoldoutSamplesUnchanged": len(target_holdout),
            "maskedTrainingIdenticalToControl": not bool(flag_array.any()),
            "targetPastOnlyStrata": strata,
            "candidates": {
                name: {
                    "unfilteredTrain": {"sourceTest": control_src[name], "targetHeldout": control_tgt[name]},
                    "maskedTrain": {"sourceTest": masked_src[name], "targetHeldout": masked_tgt[name]},
                    "targetMaeDifferenceMaskedMinusUnfiltered": (
                        masked_tgt[name]["mae"] - control_tgt[name]["mae"]
                    ),
                }
                for name in CANDIDATE_ORDER
            },
        }
    return {
        "schemaVersion": SCHEMA_VERSION,
        "researchOnly": True,
        "deploymentEligible": False,
        "modelSelectionChanged": False,
        "parameter": "DO",
        "minimumPastOnlyConstantMinutes": minutes,
        "source": {"pondId": experiment["source"]["pondId"],
                   "sha256": experiment["source"]["sha256"],
                   "pastOnlyFlaggedObservedOrigins": len(source_flags)},
        "target": {"pondId": experiment["target"]["pondId"],
                   "sha256": experiment["target"]["sha256"],
                   "pastOnlyFlaggedObservedOrigins": len(target_flags)},
        "selectionRule": "Fixed candidates only; original source walk-forward selection unchanged",
        "testWindowRule": "Both arms scored on the exact same, unfiltered source-test and target-holdout origins",
        "results": results,
        "limitations": [
            "The training exclusion is a past-only screening rule, not a sensor-fault diagnosis.",
            "All DO values and units are unverified; no g/ml to mg/L conversion is performed.",
            "Only source training origins are masked; input history and future labels are never imputed or modified.",
            "An origin can be flagged without implying that its future label is erroneous.",
            "Long constant values might represent real pond stability or measurement quantization.",
            "Target outcomes are descriptive only and cannot select the filter, model, or threshold.",
            "The two ponds have been examined repeatedly; independent field validation is still required.",
            "Other parameters and all live inference services are unchanged.",
        ],
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="DO training quality sensitivity, research only")
    parser.add_argument("--dataset", choices=("kaggle", "hourly"), required=True)
    parser.add_argument("--input", type=Path, help="Kaggle ZIP")
    parser.add_argument("--source", type=Path, help="Source hourly CSV")
    parser.add_argument("--target", type=Path, help="Target hourly CSV")
    parser.add_argument("--experiment", type=Path, required=True,
                        help="Existing source-only walk-forward multi-horizon JSON")
    parser.add_argument("--run-audit", type=Path, required=True,
                        help="Timestamp-aligned constant-run audit using 180 minutes")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.dataset == "kaggle":
            if args.input is None or args.source is not None or args.target is not None:
                raise ValueError("Kaggle requires --input only")
        elif args.input is not None or args.source is None or args.target is None:
            raise ValueError("Hourly requires --source and --target only")
        if any(args.output.resolve() == path.resolve() for path in
               (args.input, args.source, args.target, args.experiment, args.run_audit) if path):
            raise ValueError("Output cannot overwrite a dataset or input audit")
        experiment = json.loads(args.experiment.read_text(encoding="utf-8"))
        run_audit = json.loads(args.run_audit.read_text(encoding="utf-8"))
        if args.dataset == "kaggle":
            source_id = experiment["source"]["pondId"]
            target_id = experiment["target"]["pondId"]
            if (not isinstance(source_id, str) or not isinstance(target_id, str)
                    or not source_id.endswith(".csv") or not target_id.endswith(".csv")
                    or source_id == target_id):
                raise ValueError("Experiment requires distinct Kaggle member names")
            source, source_loader = load_kaggle(args.input, source_id)
            target, target_loader = load_kaggle(args.input, target_id)
            source_sha256, target_sha256 = _checksum(args.input, source_id), _checksum(args.input, target_id)
            step_seconds = 300
        else:
            source_id, target_id = str(args.source.resolve()), str(args.target.resolve())
            source, source_loader = load_monteria(args.source)
            target, target_loader = load_monteria(args.target)
            source_sha256, target_sha256 = _checksum(args.source), _checksum(args.target)
            step_seconds = 3600
        for label, identity, digest, loader in (
            ("source", source_id, source_sha256, source_loader),
            ("target", target_id, target_sha256, target_loader),
        ):
            reference = experiment.get(label, {})
            if (reference.get("pondId") != identity or reference.get("sha256") != digest
                    or reference.get("audit") != loader):
                raise ValueError(f"{label}: dataset identity, SHA256, or loader audit mismatch")
        report = evaluate_do_training_sensitivity(
            source, target, experiment=experiment, run_audit=run_audit, step_seconds=step_seconds,
        )
        report["experimentSha256"] = _checksum(args.experiment)
        report["constantRunAuditSha256"] = _checksum(args.run_audit)
    except (ValueError, OSError, KeyError, TypeError, json.JSONDecodeError) as error:
        parser.error(str(error))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for horizon, entry in report["results"].items():
        if entry["status"] != "research_comparison_only":
            print(f"DO +{int(horizon)//60}h: {entry['status']}")
            continue
        selected = entry["fixedSourceSelectedCandidate"]
        rows = entry["candidates"][selected]
        print(f"DO +{int(horizon)//60}h: excluded {entry['sourceTrainExcluded']}/{entry['sourceTrainAll']} "
              f"source training windows; original-selected={selected}; "
              f"target MAE control={rows['unfilteredTrain']['targetHeldout']['mae']:.4f}, "
              f"masked={rows['maskedTrain']['targetHeldout']['mae']:.4f}")
    print(f"Research report: {args.output}")
    print("RESEARCH ONLY: sensitivity findings cannot select a filter, model, or deployment")


if __name__ == "__main__":
    main()
