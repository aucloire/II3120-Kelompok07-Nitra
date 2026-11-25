"""Read-only provenance, observed-cadence and multi-horizon coverage audit.

The audit is tied to an existing multi-horizon experiment. It DOES NOT train,
select, approve, export or run a forecasting model. All timestamps are labels
in the source dataset's clock, not verified instants or evidence of calibration.
"""

import argparse
import json
import math
from pathlib import Path
from typing import Any

from ai.forecasting.experiment import FORECAST_PARAMETERS, load_kaggle, load_monteria
from ai.forecasting.features import from_epoch
from ai.forecasting.horizon_features import (
    AUXILIARY_LAG_HOURS,
    FEATURE_SCHEMA,
    LOOKBACK_SECONDS,
    SUPPORTED_HOURS,
    SUPPORTED_STEPS,
    TARGET_LAG_HOURS,
)
from ai.forecasting.multi_horizon import SCHEMA_VERSION as EXPERIMENT_SCHEMA
from ai.forecasting.transfer_validation import _checksum

AUDIT_SCHEMA = "nitra-forecast-coverage-v1"


def _is_observed(values: dict[int, float], timestamp: int) -> bool:
    value = values.get(timestamp)
    return value is not None and math.isfinite(float(value))


def _percentage(numerator: int, denominator: int) -> float | None:
    return 100.0 * numerator / denominator if denominator else None


def measurement_audit(values: dict[int, float], *, step_seconds: int) -> dict[str, Any]:
    """Describe *accepted, aggregated* observations, not raw sensor packets.

    Consecutive equal readings are descriptive only; equality is not a sensor
    fault diagnosis. Missing timestamps are inferred within the observed span.
    """
    if step_seconds not in SUPPORTED_STEPS:
        raise ValueError("Unsupported observation cadence")
    if any(type(t) is not int or not math.isfinite(float(v)) for t, v in values.items()):
        raise ValueError("Observations must have integer timestamps and finite numeric values")
    ordered = sorted(t for t in values if t % step_seconds == 0)
    off_grid = len(values) - len(ordered)
    if not ordered:
        return {
            "status": "missing_observations", "observedBuckets": 0,
            "offGridObservations": off_grid, "firstLocalLabel": None,
            "lastLocalLabel": None, "expectedBucketsWithinSpan": 0,
            "unobservedBucketsWithinSpan": 0, "largestGapMissingBuckets": 0,
            "consecutivePairs": 0, "equalConsecutivePairs": 0,
            "equalConsecutiveFraction": None,
            "longestIdenticalRunBuckets": 0,
            "longestIdenticalRunMinutes": 0,
        }
    largest_gap = 0
    equal_pairs = 0
    adjacent_pairs = 0
    run = longest_run = 1
    for previous, current in zip(ordered, ordered[1:]):
        delta = current - previous
        if delta == step_seconds:
            adjacent_pairs += 1
            if values[previous] == values[current]:
                equal_pairs += 1
                run += 1
            else:
                run = 1
        else:
            largest_gap = max(largest_gap, delta // step_seconds - 1)
            run = 1
        longest_run = max(longest_run, run)
    expected = (ordered[-1] - ordered[0]) // step_seconds + 1
    return {
        "status": "observed_unverified", "observedBuckets": len(ordered),
        "offGridObservations": off_grid,
        "firstLocalLabel": from_epoch(ordered[0]).isoformat(),
        "lastLocalLabel": from_epoch(ordered[-1]).isoformat(),
        "expectedBucketsWithinSpan": expected,
        "unobservedBucketsWithinSpan": expected - len(ordered),
        "largestGapMissingBuckets": largest_gap,
        "consecutivePairs": adjacent_pairs,
        "equalConsecutivePairs": equal_pairs,
        "equalConsecutiveFraction": equal_pairs / adjacent_pairs if adjacent_pairs else None,
        "longestIdenticalRunBuckets": longest_run,
        "longestIdenticalRunMinutes": longest_run * step_seconds // 60,
    }


def horizon_coverage(
    observations: dict[str, dict[int, float]],
    parameter: str,
    *,
    step_seconds: int,
    horizon_hours: int,
    auxiliaries: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Count exact-time past feature readiness separately from future labels.

    Origins are observed aligned target readings. The retrospective denominator
    includes early history warm-up and the right-hand interval without labels.
    Exclusion counts are mutually exclusive in past-target, auxiliary, label
    order. They are NOT classifications of sensor hardware failure.
    """
    if parameter not in FORECAST_PARAMETERS:
        raise ValueError("Unsupported forecast parameter")
    if step_seconds not in SUPPORTED_STEPS or horizon_hours not in SUPPORTED_HOURS:
        raise ValueError("Unsupported cadence or horizon")
    if (len(auxiliaries) != len(set(auxiliaries)) or parameter in auxiliaries
            or any(code not in ("DO", "PH", "TEMPERATURE") for code in auxiliaries)):
        raise ValueError("Invalid optional auxiliary parameters")
    measured = observations.get(parameter, {})
    origins = sorted(t for t in measured if t % step_seconds == 0)
    found = {
        "observedOrigins": len(origins),
        "pastOnlyFeatureReadyOrigins": 0,
        "futureLabelAvailableOrigins": 0,
        "retrospectivelyScorableOrigins": 0,
        "excludedMissingTargetHistory": 0,
        "excludedMissingAuxiliaryHistory": 0,
        "excludedMissingFutureLabel": 0,
    }
    recent_offsets = range(3600 // step_seconds + 1)
    offset = horizon_hours * 3600
    for origin in origins:
        future_available = _is_observed(measured, origin + offset)
        if future_available:
            found["futureLabelAvailableOrigins"] += 1
        season_timestamp = origin + offset - LOOKBACK_SECONDS
        history_ok = (
            _is_observed(measured, season_timestamp)
            and all(_is_observed(measured, origin - hour * 3600)
                    for hour in TARGET_LAG_HOURS)
            and all(_is_observed(measured, origin - index * step_seconds)
                    for index in recent_offsets)
        )
        if not history_ok:
            found["excludedMissingTargetHistory"] += 1
            continue
        auxiliaries_ok = all(
            _is_observed(observations.get(code, {}), origin - hour * 3600)
            for code in auxiliaries for hour in AUXILIARY_LAG_HOURS
        )
        if not auxiliaries_ok:
            found["excludedMissingAuxiliaryHistory"] += 1
            continue
        found["pastOnlyFeatureReadyOrigins"] += 1
        if not future_available:
            found["excludedMissingFutureLabel"] += 1
            continue
        found["retrospectivelyScorableOrigins"] += 1
    found["pastOnlyFeatureCoveragePctOfObservedOrigins"] = _percentage(
        found["pastOnlyFeatureReadyOrigins"], len(origins))
    found["retrospectiveCoveragePctOfObservedOrigins"] = _percentage(
        found["retrospectivelyScorableOrigins"], len(origins))
    found["historicalLabelCoveragePctOfFeatureReadyOrigins"] = _percentage(
        found["retrospectivelyScorableOrigins"], found["pastOnlyFeatureReadyOrigins"])
    return found


def audit_experiment(
    experiment: dict,
    source: dict[str, dict[int, float]],
    target: dict[str, dict[int, float]],
    *,
    source_id: str,
    target_id: str,
    source_sha256: str,
    target_sha256: str,
    step_seconds: int,
    source_loader_audit: dict | None = None,
    target_loader_audit: dict | None = None,
) -> dict[str, Any]:
    """Reject mixed inputs or inconsistent counts; never reinterpret a model score."""
    if (experiment.get("schemaVersion") != EXPERIMENT_SCHEMA
            or experiment.get("researchOnly") is not True
            or experiment.get("deploymentEligible") is not False
            or experiment.get("featureSchemaVersion") != FEATURE_SCHEMA):
        raise ValueError("Expected a matching research-only multi-horizon experiment")
    if step_seconds not in SUPPORTED_STEPS or experiment.get("historyIntervalMinutes") != step_seconds // 60:
        raise ValueError("Experiment cadence differs from loaded observations")
    for label, identity, checksum in (
        ("source", source_id, source_sha256), ("target", target_id, target_sha256)
    ):
        existing = experiment.get(label, {})
        if (existing.get("pondId") != identity or existing.get("sha256") != checksum
                or len(checksum) != 64):
            raise ValueError(f"{label} identifier or dataset SHA256 mismatch")
        loader = source_loader_audit if label == "source" else target_loader_audit
        if existing.get("audit") and loader is not None and existing["audit"] != loader:
            raise ValueError(f"{label} loader provenance differs from experiment")
    if source_id == target_id or source_sha256 == target_sha256:
        raise ValueError("Source and target datasets must differ")
    minutes = experiment.get("horizonsMinutes")
    if (not isinstance(minutes, list) or not minutes or len(minutes) != len(set(minutes))
            or any(type(m) is not int or m // 60 not in SUPPORTED_HOURS
                   or m % 60 for m in minutes)):
        raise ValueError("Unsupported experiment horizons")
    rows = experiment.get("results")
    if not isinstance(rows, dict) or set(rows) != set(FORECAST_PARAMETERS):
        raise ValueError("Experiment must report all four independent parameters")
    result: dict[str, Any] = {
        "schemaVersion": AUDIT_SCHEMA,
        "researchOnly": True,
        "deploymentEligible": False,
        "derivedFrom": {
            "experimentSchemaVersion": EXPERIMENT_SCHEMA,
            "featureSchemaVersion": FEATURE_SCHEMA,
            "sourceOnlySelectionMethod": experiment.get("selection", {}).get("method"),
            "horizonsMinutes": list(minutes),
            "historyIntervalMinutes": step_seconds // 60,
        },
        "provenance": {
            "source": {"pondId": source_id, "sha256": source_sha256,
                       "loaderAudit": source_loader_audit or {}},
            "target": {"pondId": target_id, "sha256": target_sha256,
                       "loaderAudit": target_loader_audit or {}},
            "verifiedUtcTimestamps": False,
            "verifiedPhysicalUnits": False,
            "verifiedSensorCalibration": False,
            "verifiedIndependentPondProvenance": False,
        },
        "measurements": {
            side: {parameter: measurement_audit(data.get(parameter, {}), step_seconds=step_seconds)
                   for parameter in FORECAST_PARAMETERS}
            for side, data in (("source", source), ("target", target))
        },
        "coverage": {},
        "limitations": [
            "Counts refer to accepted, aggregated time buckets, not raw sensor packets.",
            "An absent time bucket is not proof of telemetry failure; dataset boundaries and clock labels matter.",
            "Repeated equal measurements may be normal resolution or quantization, not a confirmed stuck sensor.",
            "Past-only feature readiness does not establish valid real-time predictions.",
            "Retrospective scorability requires an observed future label; it is not live forecast availability.",
            "Source-local timestamps, physical units, calibration and pond independence remain unverified.",
            "The Kaggle DO header is g/ml; values must not be interpreted as verified mg/L.",
            "No forecasting model is selected, refitted or made operational by this audit.",
        ],
    }
    for parameter in FORECAST_PARAMETERS:
        by_horizon = rows[parameter]
        if not isinstance(by_horizon, dict) or set(by_horizon) != {str(m) for m in minutes}:
            raise ValueError(f"Missing parameter or horizon in experiment: {parameter}")
        result["coverage"][parameter] = {}
        for horizon in minutes:
            row = by_horizon[str(horizon)]
            if row.get("status") not in ("evaluated_not_deployed", "unavailable"):
                raise ValueError("Unexpected research evaluation status")
            raw_auxiliaries = row.get("auxiliaryParameters", [])
            if not isinstance(raw_auxiliaries, list) or any(not isinstance(s, str) for s in raw_auxiliaries):
                raise ValueError("Invalid experiment auxiliary list")
            auxiliaries = tuple(raw_auxiliaries)
            sides = {
                "source": horizon_coverage(source, parameter, step_seconds=step_seconds,
                                           horizon_hours=horizon // 60, auxiliaries=auxiliaries),
                "target": horizon_coverage(target, parameter, step_seconds=step_seconds,
                                           horizon_hours=horizon // 60, auxiliaries=auxiliaries),
            }
            for side, field in (("source", "usableSourceWindows"),
                                ("target", "usableTargetWindows")):
                if field in row and row[field] != sides[side]["retrospectivelyScorableOrigins"]:
                    raise ValueError(f"Experiment {parameter} +{horizon}m {field} mismatch")
            count = row.get("samples", {}).get("targetHeldout", 0)
            if (type(count) is not int or count < 0
                    or count > sides["target"]["retrospectivelyScorableOrigins"]):
                raise ValueError("Invalid held-out sample count")
            if row["status"] == "evaluated_not_deployed" and count == 0:
                raise ValueError("Evaluated entry requires held-out examples")
            result["coverage"][parameter][str(horizon)] = {
                "experimentStatus": row["status"],
                "auxiliaryParameters": list(auxiliaries),
                "source": sides["source"],
                "target": sides["target"],
                "targetHeldoutScoredSamples": count,
            }
    return result


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Read-only Nitra dataset quality / horizon coverage audit")
    parser.add_argument("--dataset", choices=("kaggle", "hourly"), required=True)
    parser.add_argument("--input", type=Path, help="Kaggle ZIP")
    parser.add_argument("--source", type=Path, help="Source hourly CSV")
    parser.add_argument("--target", type=Path, help="Target hourly CSV")
    parser.add_argument("--experiment", type=Path, required=True,
                        help="Existing multi_horizon research JSON from the same source and target")
    parser.add_argument("--output", type=Path, required=True, help="Research audit JSON")
    args = parser.parse_args(argv)
    try:
        if args.dataset == "kaggle":
            if args.input is None or args.source is not None or args.target is not None:
                raise ValueError("Kaggle requires --input only")
        elif args.input is not None or args.source is None or args.target is None:
            raise ValueError("Hourly requires --source and --target only")
        protected_paths = [args.experiment, args.input, args.source, args.target]
        if any(args.output.resolve() == path.resolve() for path in protected_paths if path is not None):
            raise ValueError("Audit output must not overwrite an input dataset or experiment")
        experiment = json.loads(args.experiment.read_text(encoding="utf-8"))
        experiment_digest = _checksum(args.experiment)
        if args.dataset == "kaggle":
            source_id = experiment["source"]["pondId"]
            target_id = experiment["target"]["pondId"]
            if (not isinstance(source_id, str) or not isinstance(target_id, str)
                    or not source_id.endswith(".csv") or not target_id.endswith(".csv")
                    or source_id == target_id):
                raise ValueError("Kaggle experiment must identify distinct CSV members")
            source_digest = _checksum(args.input, source_id)
            target_digest = _checksum(args.input, target_id)
            source, source_loader = load_kaggle(args.input, source_id)
            target, target_loader = load_kaggle(args.input, target_id)
            step_seconds = 300
        else:
            source_id, target_id = str(args.source.resolve()), str(args.target.resolve())
            source_digest, target_digest = _checksum(args.source), _checksum(args.target)
            source, source_loader = load_monteria(args.source)
            target, target_loader = load_monteria(args.target)
            step_seconds = 3600
        audited = audit_experiment(
            experiment, source, target, source_id=source_id, target_id=target_id,
            source_sha256=source_digest, target_sha256=target_digest,
            step_seconds=step_seconds,
            source_loader_audit=source_loader, target_loader_audit=target_loader,
        )
        audited["derivedFrom"]["experimentSha256"] = experiment_digest
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        parser.error(str(error))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(audited, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for parameter, horizons in audited["coverage"].items():
        for minutes, row in horizons.items():
            observed = row["target"]["observedOrigins"]
            ready = row["target"]["pastOnlyFeatureReadyOrigins"]
            scorable = row["target"]["retrospectivelyScorableOrigins"]
            print(f"{parameter} +{int(minutes)//60}h: target past-ready={ready}/{observed}; "
                  f"retrospectively scorable={scorable}/{observed}; "
                  f"evaluation={row['experimentStatus']}")
    print(f"Research coverage audit: {args.output}")
    print("RESEARCH ONLY: no live forecast readiness, physical units or sensor faults confirmed")


if __name__ == "__main__":
    main()
