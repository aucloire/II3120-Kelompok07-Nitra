"""Read-only, bidirectional review of source-selected research forecasts.

Holdout outcomes are descriptive: they must never alter which model each source
pond chose on validation, approve deployment, or infer sensor correctness.
"""

import argparse
import json
import math
import re
from pathlib import Path

from ai.forecasting.experiment import FORECAST_PARAMETERS
from ai.forecasting.multivariate_transfer import choose_on_source

CANDIDATES = ("persistence", "univariateRandomForest", "multivariateRandomForest")
SCHEMA_VERSION = "nitra-generalization-review-v1"
SOURCE_SCHEMA_VERSION = "nitra-multivariate-transfer-v1"


def _record(value: object, context: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{context} must be an object")
    return value


def _nonnegative(value: object, context: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise ValueError(f"{context} must be a finite, nonnegative number")
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{context} must be a finite, nonnegative number")
    return number


def _score(value: object, context: str) -> dict:
    score = _record(value, context)
    return {metric: _nonnegative(score.get(metric), f"{context}.{metric}")
            for metric in ("mae", "rmse")}


def _fingerprint(report: dict, label: str, role: str) -> tuple[str, str]:
    source = _record(report.get(role), f"{label}.{role}")
    pond_id = source.get("pondId")
    digest = source.get("sha256")
    if not isinstance(pond_id, str) or not pond_id.strip():
        raise ValueError(f"{label}.{role}.pondId must be a nonempty string")
    if not isinstance(digest, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", digest):
        raise ValueError(f"{label}.{role}.sha256 must be a dataset SHA-256 digest")
    return pond_id, digest.lower()


def _validate_report(report: dict, label: str) -> dict:
    report = _record(report, label)
    if (report.get("schemaVersion") != SOURCE_SCHEMA_VERSION
            or report.get("researchOnly") is not True
            or report.get("deploymentEligible") is not False
            or report.get("fieldValidated") is not False):
        raise ValueError(f"{label} must be an unapproved research-only multivariate report")
    if report.get("horizonMinutes") != 60 or report.get("historyIntervalMinutes") not in (5, 60):
        raise ValueError(f"{label} uses an incompatible forecast horizon or sampling interval")
    selection = _record(report.get("selection"), f"{label}.selection")
    improvement = selection.get("minimumRelativeMaeImprovement")
    if (selection.get("basedOn") != "source_validation_only"
            or isinstance(improvement, bool)
            or not isinstance(improvement, (int, float))
            or not math.isfinite(improvement)
            or not 0 < improvement < 1):
        raise ValueError(f"{label} has an invalid source-only model-selection rule")
    if report.get("targetUse") != "last_20_percent_chronological_holdout_scoring_only":
        raise ValueError(f"{label} does not describe a held-out target scoring protocol")
    source = _fingerprint(report, label, "source")
    target = _fingerprint(report, label, "target")
    if source == target or source[0] == target[0] or source[1] == target[1]:
        raise ValueError(f"{label} has identical source and target identities")
    results = _record(report.get("results"), f"{label}.results")
    if set(results) != set(FORECAST_PARAMETERS):
        raise ValueError(f"{label} must report exactly the four forecasting parameters")
    return report


def _relative_improvement(baseline_mae: float, candidate_mae: float) -> float | None:
    """Positive means candidate improves upon persistence on identical samples."""
    return 100 * (baseline_mae - candidate_mae) / baseline_mae if baseline_mae > 0 else None


def _review_direction(report: dict, code: str, label: str) -> dict:
    row = _record(report["results"][code], f"{label}.{code}")
    if row.get("status") == "unavailable":
        reason = row.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError(f"{label}.{code} lacks an unavailability reason")
        return {"status": "unavailable", "reason": reason}
    if row.get("status") != "evaluated_not_deployed":
        raise ValueError(f"{label}.{code} has an unexpected research status")
    if row.get("targetLabelsUsedForModelSelection") is not False:
        raise ValueError(f"{label}.{code} may have used target labels for model selection")
    counts = _record(row.get("comparableSamples"), f"{label}.{code}.comparableSamples")
    holdout_samples = counts.get("targetHeldout")
    if isinstance(holdout_samples, bool) or not isinstance(holdout_samples, int) or holdout_samples < 20:
        raise ValueError(f"{label}.{code} has insufficient held-out samples")
    metrics = _record(row.get("targetHeldout"), f"{label}.{code}.targetHeldout")
    if set(metrics) != set(CANDIDATES):
        raise ValueError(f"{label}.{code} has incomplete candidate scores")
    scored = {candidate: _score(metrics[candidate], f"{label}.{code}.{candidate}")
              for candidate in CANDIDATES}
    chosen = row.get("selectedOnSourceValidation")
    if chosen not in CANDIDATES:
        raise ValueError(f"{label}.{code} has an unknown source-selected candidate")
    validation = _record(row.get("validation"), f"{label}.{code}.validation")
    val_scores = {candidate: _score(validation.get(candidate), f"{label}.{code}.validation.{candidate}")
                  for candidate in CANDIDATES}
    minimum = report["selection"]["minimumRelativeMaeImprovement"]
    if choose_on_source(val_scores, minimum) != chosen:
        raise ValueError(f"{label}.{code} selection disagrees with source validation")
    selected_metric = _score(row.get("selectedTargetHeldout"), f"{label}.{code}.selectedTargetHeldout")
    if any(not math.isclose(selected_metric[key], scored[chosen][key], rel_tol=1e-10, abs_tol=1e-12)
           for key in ("mae", "rmse")):
        raise ValueError(f"{label}.{code} selected metrics do not match source-selected candidate")
    baseline_mae = scored["persistence"]["mae"]
    candidates = {
        name: {
            **scored[name],
            "relativeMaeImprovementPercentVsPersistence": _relative_improvement(
                baseline_mae, scored[name]["mae"]),
        }
        for name in CANDIDATES
    }
    shift = row.get("shiftDiagnostics")
    context = None
    if shift is not None:
        label_distribution = _record(_record(shift, "shiftDiagnostics").get("labelDistribution"),
                                     "shiftDiagnostics.labelDistribution")
        outside = label_distribution.get("targetOutsideSourceTrainP10P90Fraction")
        if isinstance(outside, bool) or not isinstance(outside, (int, float)) or not math.isfinite(outside) or not 0 <= outside <= 1:
            raise ValueError(f"{label}.{code} has invalid distribution diagnostic")
        context = {"targetOutsideSourceTrainP10P90Fraction": float(outside)}
    return {
        "status": "evaluated_not_deployed",
        "sourceSelectedCandidate": chosen,
        "targetHeldoutSamples": holdout_samples,
        "candidateScores": candidates,
        "selectedUnderperformsPersistenceOnTarget": (
            chosen != "persistence" and scored[chosen]["mae"] > baseline_mae),
        "distributionContext": context,
    }


def _evidence_classification(values: list[float | None], threshold_percent: float) -> str:
    if any(v is None for v in values):
        return "undefined_zero_persistence_mae"
    if all(v >= threshold_percent for v in values):
        return "improves_both_heldouts"
    if all(v <= 0 for v in values):
        return "no_improvement_on_either_heldout"
    return "mixed_or_below_threshold"


def review_bidirectional(forward: dict, reverse: dict) -> dict:
    """Summarize *existing* tests from both directions; never reselect models."""
    a = _validate_report(forward, "forward")
    b = _validate_report(reverse, "reverse")
    forward_source = _fingerprint(a, "forward", "source")
    forward_target = _fingerprint(a, "forward", "target")
    reverse_source = _fingerprint(b, "reverse", "source")
    reverse_target = _fingerprint(b, "reverse", "target")
    if forward_source != reverse_target or forward_target != reverse_source:
        raise ValueError("The two reports do not describe the same datasets in reversed directions")
    if (a["historyIntervalMinutes"] != b["historyIntervalMinutes"]
            or a.get("featureSchema") != b.get("featureSchema")
            or a["selection"]["minimumRelativeMaeImprovement"] != b["selection"]["minimumRelativeMaeImprovement"]):
        raise ValueError("Reports must use matching history, feature, and selection contracts")
    first_direction = f"{forward_source[0]} -> {forward_target[0]}"
    second_direction = f"{forward_target[0]} -> {forward_source[0]}"
    min_gain = 100 * a["selection"]["minimumRelativeMaeImprovement"]
    results = {}
    for code in FORECAST_PARAMETERS:
        forward_row = _review_direction(a, code, first_direction)
        reverse_row = _review_direction(b, code, second_direction)
        directions = {"forward": forward_row, "reverse": reverse_row}
        if any(row["status"] != "evaluated_not_deployed" for row in directions.values()):
            results[code] = {
                "status": "unavailable" if all(row["status"] == "unavailable" for row in directions.values())
                          else "incomplete_bidirectional_evidence",
                "directions": directions,
                "candidateEvidence": None,
            }
            continue
        evidence = {}
        for candidate in CANDIDATES[1:]:
            gains = [row["candidateScores"][candidate]["relativeMaeImprovementPercentVsPersistence"]
                     for row in directions.values()]
            evidence[candidate] = {
                "forwardImprovementPercent": gains[0],
                "reverseImprovementPercent": gains[1],
                "heldoutEvidence": _evidence_classification(gains, min_gain),
            }
        results[code] = {
            "status": "bidirectional_diagnostic_only",
            "directions": directions,
            "candidateEvidence": evidence,
            "sourceSelectedModelRegressedOnTargetIn": [
                direction for direction, row in directions.items()
                if row["selectedUnderperformsPersistenceOnTarget"]
            ],
        }
    return {
        "schemaVersion": SCHEMA_VERSION,
        "researchOnly": True,
        "deploymentEligible": False,
        "fieldValidated": False,
        "comparison": {
            "forward": first_direction,
            "reverse": second_direction,
            "sourceFirstSha256": forward_source[1],
            "sourceSecondSha256": forward_target[1],
            "historyIntervalMinutes": a["historyIntervalMinutes"],
            "horizonMinutes": 60,
            "minimumSourceValidationMaeImprovementPercent": min_gain,
        },
        "selectionPolicy": "unaltered_source_validation_selections_only",
        "targetUse": "read_only_post_hoc_holdout_diagnostics_not_model_selection",
        "results": results,
        "limitations": [
            "Forward and reverse MAE are measured on different target ponds; never rank model quality by comparing raw errors across directions.",
            "Holdout comparisons are exploratory and already inspected, not pristine blind evidence.",
            "Research-only historical readings have unverified units, timestamps, calibration, and sensor provenance.",
            "Neither this comparison nor apparent held-out gains allow changing source-trained candidate selection or operational deployment.",
            "Missing salinity remains unavailable; no synthetic measurements or forecasts are produced.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only bidirectional generalization diagnostics")
    parser.add_argument("--forward", required=True, type=Path, help="Source A to B research JSON")
    parser.add_argument("--reverse", required=True, type=Path, help="Source B to A research JSON")
    parser.add_argument("--output", required=True, type=Path, help="New research review JSON")
    args = parser.parse_args(argv)
    try:
        first = json.loads(args.forward.read_text(encoding="utf-8"))
        second = json.loads(args.reverse.read_text(encoding="utf-8"))
        if args.forward.resolve() == args.reverse.resolve():
            raise ValueError("Forward and reverse inputs must be different files")
        report = review_bidirectional(first, second)
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for code, entry in report["results"].items():
        if entry["status"] != "bidirectional_diagnostic_only":
            print(f"{code}: {entry['status']}")
            continue
        observations = entry["candidateEvidence"]
        uni = observations["univariateRandomForest"]["heldoutEvidence"]
        multi = observations["multivariateRandomForest"]["heldoutEvidence"]
        print(f"{code}: univariate={uni}, multivariate={multi}; "
              f"source-selected regression on target={entry['sourceSelectedModelRegressedOnTargetIn']}")
    print(f"Research review: {args.output}")
    print("RESEARCH ONLY: target holdout is post-hoc; no operational model selection or deployment")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
