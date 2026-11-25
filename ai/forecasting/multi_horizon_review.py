"""Post-hoc two-direction audit of direct multi-horizon research forecasts.

This module reads existing reports; it never fits, selects, exports, or deploys
models. Target-pond labels are used only for descriptive held-out comparisons.
"""

import argparse
import json
import math
import re
from pathlib import Path

from ai.forecasting.experiment import FORECAST_PARAMETERS
from ai.forecasting.horizon_features import SUPPORTED_HOURS
from ai.forecasting.horizon_models import CANDIDATE_ORDER, choose_by_validation
from ai.forecasting.multi_horizon import SCHEMA_VERSION as INPUT_SCHEMA_VERSION
from ai.forecasting.walk_forward_selection import (
    FOLD_COUNT,
    MAX_FOLD_MAE_REGRESSION,
    MIN_POSITIVE_FOLDS,
    select_from_walk_forward,
)

SCHEMA_VERSION = "nitra-multi-horizon-review-v1"


def _object(value: object, field: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be an object")
    return value


def _nonnegative(value: object, field: str) -> float:
    if (isinstance(value, bool) or not isinstance(value, (float, int))
            or not math.isfinite(value) or value < 0):
        raise ValueError(f"{field} must be a finite nonnegative number")
    return float(value)


def _scores(value: object, field: str) -> dict[str, dict[str, float]]:
    by_candidate = _object(value, field)
    if set(by_candidate) != set(CANDIDATE_ORDER):
        raise ValueError(f"{field} must contain all five candidates")
    return {
        name: {metric: _nonnegative(_object(by_candidate[name], f"{field}.{name}").get(metric),
                                    f"{field}.{name}.{metric}")
               for metric in ("mae", "rmse")}
        for name in CANDIDATE_ORDER
    }


def _identity(report: dict, role: str, label: str) -> tuple[str, str]:
    field = f"{label}.{role}"
    entry = _object(report.get(role), field)
    pond_id, checksum = entry.get("pondId"), entry.get("sha256")
    if not isinstance(pond_id, str) or not pond_id.strip():
        raise ValueError(f"{field}.pondId must be nonempty")
    if not isinstance(checksum, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", checksum):
        raise ValueError(f"{field}.sha256 must be SHA-256")
    return pond_id, checksum.lower()


def _validate_report(report: object, label: str) -> tuple[dict, tuple[int, ...]]:
    document = _object(report, label)
    if (document.get("schemaVersion") != INPUT_SCHEMA_VERSION
            or document.get("researchOnly") is not True
            or document.get("deploymentEligible") is not False
            or document.get("fieldValidated") is not False):
        raise ValueError(f"{label} must be an unapproved multi-horizon research report")
    if (document.get("historyIntervalMinutes") not in (5, 60)
            or document.get("historyContextHours") != 24
            or document.get("targetUse") != "final_20_percent_scoring_only"):
        raise ValueError(f"{label} has an incompatible held-out forecast protocol")
    selection = _object(document.get("selection"), f"{label}.selection")
    threshold = selection.get("minimumRelativeMaeImprovement")
    if (selection.get("basedOn") != "source_validation_only"
            or selection.get("candidatePreferenceOnTie") != list(CANDIDATE_ORDER)
            or isinstance(threshold, bool) or not isinstance(threshold, (int, float))
            or not math.isfinite(threshold) or not 0 < threshold < 1):
        raise ValueError(f"{label} has an invalid source-only selection contract")
    method = selection.get("method", "single_split")
    if method not in ("single_split", "walk_forward"):
        raise ValueError(f"{label} has an unsupported selection method")
    if method == "walk_forward" and (
            selection.get("walkForwardFolds") != FOLD_COUNT
            or selection.get("minimumPositiveFolds") != MIN_POSITIVE_FOLDS
            or selection.get("maximumFoldMaeRegression") != MAX_FOLD_MAE_REGRESSION):
        raise ValueError(f"{label} has an invalid walk-forward selection contract")
    horizons = document.get("horizonsMinutes")
    valid = {hour * 60 for hour in SUPPORTED_HOURS}
    if (not isinstance(horizons, list) or not horizons
            or any(type(h) is not int or h not in valid for h in horizons)
            or sorted(set(horizons)) != horizons):
        raise ValueError(f"{label} must have unique, sorted, supported horizons")
    source = _identity(document, "source", label)
    target = _identity(document, "target", label)
    if source[0] == target[0] or source[1] == target[1]:
        raise ValueError(f"{label} source and target identities cannot be identical")
    results = _object(document.get("results"), f"{label}.results")
    if set(results) != set(FORECAST_PARAMETERS):
        raise ValueError(f"{label} must contain all four forecasting parameters")
    for code, by_horizon in results.items():
        rows = _object(by_horizon, f"{label}.results.{code}")
        if set(rows) != {str(h) for h in horizons}:
            raise ValueError(f"{label}.{code} does not contain all requested horizons")
    return document, tuple(horizons)


def _gain_percent(baseline: float, candidate: float) -> float | None:
    """Positive is an improvement; undefined if persistence has zero MAE."""
    return 100.0 * (baseline - candidate) / baseline if baseline > 0 else None


def _same_score(a: dict, b: dict) -> bool:
    return all(math.isclose(a[metric], b[metric], rel_tol=1e-10, abs_tol=1e-12)
               for metric in ("mae", "rmse"))


def _verified_walk_forward_selection(
    row: dict, scores: dict, counts: dict, threshold: float, field: str
) -> str:
    audit = _object(row.get("sourceWalkForward"), f"{field}.sourceWalkForward")
    folds = audit.get("folds")
    if not isinstance(folds, list) or len(folds) != FOLD_COUNT:
        raise ValueError(f"{field} must contain exactly three walk-forward folds")
    metrics, sizes = [], []
    previous_last = None
    for fold in folds:
        part = _object(fold, f"{field}.sourceWalkForward.fold")
        train_count, validation_count = part.get("trainSamples"), part.get("validationSamples")
        if (type(train_count) is not int or train_count < 20
                or type(validation_count) is not int or validation_count < 20
                or train_count > counts["sourceTrain"]):
            raise ValueError(f"{field} has invalid walk-forward sample counts")
        last_train = part.get("lastTrainTargetTime")
        first_validation = part.get("firstValidationFeatureTime")
        last_validation = part.get("lastValidationTargetTime")
        if (any(type(value) is not int for value in
                (last_train, first_validation, last_validation))
                or not last_train < first_validation < last_validation
                or (previous_last is not None and last_validation <= previous_last)):
            raise ValueError(f"{field} has overlapping or unordered fold boundaries")
        previous_last = last_validation
        metrics.append(_scores(part.get("candidateScores"), f"{field}.fold.candidateScores"))
        sizes.append(validation_count)
    if sum(sizes) != counts["sourceValidation"]:
        raise ValueError(f"{field} has inconsistent fold sample counts")
    last_fit = audit.get("lastFinalFitTargetTime")
    first_test = audit.get("firstSourceTestFeatureTime")
    if (type(last_fit) is not int or type(first_test) is not int
            or not previous_last <= last_fit < first_test):
        raise ValueError(f"{field} has a source test leakage boundary")
    winner, pooled, stability = select_from_walk_forward(metrics, sizes, threshold)
    if (any(not _same_score(scores[name], pooled[name]) for name in CANDIDATE_ORDER)
            or audit.get("candidateStability") != stability):
        raise ValueError(f"{field} has inconsistent walk-forward selection evidence")
    return winner


def _direction_entry(report: dict, code: str, horizon: str, label: str) -> dict:
    field = f"{label}.{code}.{horizon}"
    row = _object(report["results"][code][horizon], field)
    if row.get("status") == "unavailable":
        reason = row.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError(f"{field} must state an unavailability reason")
        return {"status": "unavailable", "reason": reason}
    if row.get("status") != "evaluated_not_deployed":
        raise ValueError(f"{field} has an unsupported status")
    if row.get("targetLabelsUsedForModelSelection") is not False:
        raise ValueError(f"{field} must not select models using target labels")
    counts = _object(row.get("samples"), f"{field}.samples")
    for name in ("sourceTrain", "sourceValidation", "sourceTest", "targetHeldout"):
        count = counts.get(name)
        if type(count) is not int or count < 1:
            raise ValueError(f"{field}.samples.{name} must be positive")
    source_validation = _scores(row.get("sourceValidation"), f"{field}.sourceValidation")
    target_scores = _scores(row.get("targetHeldout"), f"{field}.targetHeldout")
    selected = row.get("selectedOnSourceValidation")
    if selected not in CANDIDATE_ORDER:
        raise ValueError(f"{field} has an unknown source-selected candidate")
    threshold = report["selection"]["minimumRelativeMaeImprovement"]
    if report["selection"].get("method", "single_split") == "walk_forward":
        expected = _verified_walk_forward_selection(row, source_validation, counts, threshold, field)
    else:
        expected = choose_by_validation(source_validation, threshold)
    if selected != expected:
        raise ValueError(f"{field} source-selected candidate conflicts with source validation")
    selected_score = _object(row.get("selectedTargetHeldout"), f"{field}.selectedTargetHeldout")
    selected_score = {metric: _nonnegative(selected_score.get(metric),
                                          f"{field}.selectedTargetHeldout.{metric}")
                      for metric in ("mae", "rmse")}
    if not _same_score(selected_score, target_scores[selected]):
        raise ValueError(f"{field} selected target scores contradict the chosen candidate")
    baseline = target_scores["persistence"]["mae"]
    computed_gains = {
        name: _gain_percent(baseline, target_scores[name]["mae"])
        for name in CANDIDATE_ORDER
    }
    reported_gains = _object(row.get("targetRelativeMaeImprovementPercentVsPersistence"),
                             f"{field}.targetRelativeMaeImprovementPercentVsPersistence")
    if set(reported_gains) != set(CANDIDATE_ORDER):
        raise ValueError(f"{field} contains incomplete reported baseline comparisons")
    for name, gain in computed_gains.items():
        reported = reported_gains[name]
        if (gain is None and reported is not None) or (gain is not None and
                (isinstance(reported, bool) or not isinstance(reported, (float, int))
                 or not math.isfinite(reported)
                 or not math.isclose(gain, reported, abs_tol=1e-8, rel_tol=1e-9))):
            raise ValueError(f"{field} contains an inconsistent baseline comparison for {name}")
    selected_gain = computed_gains[selected]
    selected_mae = target_scores[selected]["mae"]
    # These are diagnostics only. Never reselect based on target-heldout outcomes.
    return {
        "status": "evaluated_not_deployed",
        "sourceSelectedCandidate": selected,
        "targetHeldoutSamples": counts["targetHeldout"],
        "persistenceMae": baseline,
        "selectedTargetMae": selected_mae,
        "selectedTargetImprovementPercentVsPersistence": selected_gain,
        "selectedRegressedOnTarget": selected != "persistence" and selected_mae > baseline,
        "selectedTargetMaeAtLeastDoublePersistence": baseline > 0 and selected_mae >= 2 * baseline,
        "candidateImprovementPercentVsPersistence": computed_gains,
    }


def _evidence(forward: float | None, reverse: float | None, threshold: float) -> str:
    if forward is None or reverse is None:
        return "undefined_zero_baseline"
    if forward >= threshold and reverse >= threshold:
        return "improves_both_heldouts"
    if forward <= 0 and reverse <= 0:
        return "no_improvement_on_either_heldout"
    return "mixed_or_below_threshold"


def review_multi_horizon(forward: dict, reverse: dict) -> dict:
    """Compare matched horizons across reversed ponds without model selection."""
    a, a_horizons = _validate_report(forward, "forward")
    b, b_horizons = _validate_report(reverse, "reverse")
    a_source = _identity(a, "source", "forward")
    a_target = _identity(a, "target", "forward")
    b_source = _identity(b, "source", "reverse")
    b_target = _identity(b, "target", "reverse")
    if (a_source != b_target or a_target != b_source):
        raise ValueError("Reports must refer to the same datasets in reversed directions")
    if a_horizons != b_horizons:
        raise ValueError("Reports must use matching forecast horizons")
    for field in ("historyIntervalMinutes", "historyContextHours", "featureSchemaVersion",
                  "sourceSplit", "targetUse"):
        if a.get(field) != b.get(field):
            raise ValueError(f"Reports must use matching {field}")
    if a["selection"] != b["selection"]:
        raise ValueError("Reports must use matching source-selection and candidate contracts")
    threshold = 100.0 * a["selection"]["minimumRelativeMaeImprovement"]
    results = {}
    summary = {"evaluatedParameterHorizons": 0, "selectedRegressedOnTargetCases": 0,
               "selectedAtLeastDoubledBaselineMaeCases": 0,
               "candidateImprovesBothDirections": []}
    for code in FORECAST_PARAMETERS:
        by_horizon = {}
        results[code] = by_horizon
        for minutes in a_horizons:
            key = str(minutes)
            directions = {
                "forward": _direction_entry(a, code, key, "forward"),
                "reverse": _direction_entry(b, code, key, "reverse"),
            }
            if any(row["status"] != "evaluated_not_deployed" for row in directions.values()):
                by_horizon[key] = {
                    "status": ("unavailable" if all(row["status"] == "unavailable"
                               for row in directions.values())
                               else "incomplete_bidirectional_evidence"),
                    "directions": directions,
                    "candidateEvidence": None,
                }
                continue
            summary["evaluatedParameterHorizons"] += 1
            regressions = [label for label, row in directions.items()
                           if row["selectedRegressedOnTarget"]]
            doubled = [label for label, row in directions.items()
                       if row["selectedTargetMaeAtLeastDoublePersistence"]]
            summary["selectedRegressedOnTargetCases"] += len(regressions)
            summary["selectedAtLeastDoubledBaselineMaeCases"] += len(doubled)
            evidence = {}
            for candidate in CANDIDATE_ORDER[1:]:
                first = directions["forward"]["candidateImprovementPercentVsPersistence"][candidate]
                second = directions["reverse"]["candidateImprovementPercentVsPersistence"][candidate]
                label = _evidence(first, second, threshold)
                evidence[candidate] = {
                    "forwardImprovementPercent": first,
                    "reverseImprovementPercent": second,
                    "heldoutEvidence": label,
                }
                if label == "improves_both_heldouts":
                    summary["candidateImprovesBothDirections"].append({
                        "parameter": code, "horizonMinutes": minutes, "candidate": candidate,
                    })
            by_horizon[key] = {
                "status": "bidirectional_diagnostic_only",
                "directions": directions,
                "candidateEvidence": evidence,
                "sourceSelectedModelRegressedOnTargetIn": regressions,
                "sourceSelectedMaeAtLeastDoubleBaselineIn": doubled,
            }
    return {
        "schemaVersion": SCHEMA_VERSION,
        "researchOnly": True,
        "deploymentEligible": False,
        "fieldValidated": False,
        "targetLabelsUsedForModelSelection": False,
        "sourceDatasets": {
            "forward": {"pondId": a_source[0], "sha256": a_source[1]},
            "reverse": {"pondId": a_target[0], "sha256": a_target[1]},
        },
        "horizonsMinutes": list(a_horizons),
        "minimumSourceValidationImprovementPercent": threshold,
        "results": results,
        "summary": summary,
        "limitations": [
            "The two ponds and heldouts were previously inspected; this is not blind external validation.",
            "All candidate comparisons on target holdouts are descriptive and cannot reselect models.",
            "Forecast errors and units have not been calibrated for live Nitra operations.",
            "Bidirectional consistency is not an operational deployment approval.",
        ],
    }


def _format_gain(value: float | None) -> str:
    return f"{value:+.1f}%" if value is not None else "undefined (zero baseline MAE)"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Nitra research-only multi-horizon generalization review")
    parser.add_argument("--forward", type=Path, required=True)
    parser.add_argument("--reverse", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        forward = json.loads(args.forward.read_text(encoding="utf-8"))
        reverse = json.loads(args.reverse.read_text(encoding="utf-8"))
        report = review_multi_horizon(forward, reverse)
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for code, by_horizon in report["results"].items():
        for horizon, entry in by_horizon.items():
            prefix = f"{code} +{int(horizon) // 60}h"
            if entry["status"] != "bidirectional_diagnostic_only":
                print(f"{prefix}: {entry['status']}")
                continue
            first = entry["directions"]["forward"]
            second = entry["directions"]["reverse"]
            print(f"{prefix}: forward={_format_gain(first['selectedTargetImprovementPercentVsPersistence'])} "
                  f"({first['sourceSelectedCandidate']}), "
                  f"reverse={_format_gain(second['selectedTargetImprovementPercentVsPersistence'])} "
                  f"({second['sourceSelectedCandidate']}); "
                  f"regressions={entry['sourceSelectedModelRegressedOnTargetIn']}")
    print(f"Research review: {args.output}")
    print("RESEARCH ONLY: holdout outcomes cannot select models or approve deployment")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
