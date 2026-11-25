"""Research-only, timestamp-aligned analysis of constant-value sensor runs.

No measurements are discarded, no model is fitted or selected, and a repeated
value is never treated as a confirmed sensor malfunction. Timestamp labels are
source-local rather than verified UTC instants.
"""

import argparse
import json
import math
from pathlib import Path
from typing import Any

from ai.forecasting.experiment import FORECAST_PARAMETERS, load_kaggle, load_monteria
from ai.forecasting.features import from_epoch
from ai.forecasting.forecast_coverage import AUDIT_SCHEMA as COVERAGE_SCHEMA, measurement_audit
from ai.forecasting.horizon_features import SUPPORTED_STEPS
from ai.forecasting.transfer_validation import _checksum

SCHEMA_VERSION = "nitra-constant-run-audit-v1"
DEFAULT_MINIMUM_MINUTES = 180
DEFAULT_MAX_RUNS = 10


def constant_runs(values: dict[int, float], *, step_seconds: int) -> list[dict[str, Any]]:
    """Find maximal equal-valued runs, split at every missing cadence bucket.

    The reported sample duration counts buckets, as in measurement_audit; actual
    elapsed time between the first and last observations is one step shorter.
    """
    if step_seconds not in SUPPORTED_STEPS:
        raise ValueError("Unsupported observation cadence")
    if any(type(stamp) is not int or not isinstance(value, (float, int))
           or not math.isfinite(float(value)) for stamp, value in values.items()):
        raise ValueError("Observations require integer timestamps and finite numeric values")
    times = sorted(stamp for stamp in values if stamp % step_seconds == 0)
    if not times:
        return []
    runs: list[dict[str, Any]] = []
    start = previous = times[0]
    count = 1

    def append_run() -> None:
        runs.append({"start": start, "end": previous, "value": float(values[start]),
                     "buckets": count})

    for current in times[1:]:
        if current - previous == step_seconds and values[current] == values[previous]:
            count += 1
        else:
            append_run()
            start, count = current, 1
        previous = current
    append_run()
    return runs


def _coobserved_interval(
    other_values: dict[int, float], *, start: int, end: int, step_seconds: int,
) -> dict[str, Any]:
    """Observe other parameters at the exact same clock labels, without filling gaps."""
    stamps = list(range(start, end + step_seconds, step_seconds))
    observed = [(stamp, other_values[stamp]) for stamp in stamps if stamp in other_values]
    distinct = len({value for _, value in observed})
    changes = sum(
        observed[index][0] - observed[index - 1][0] == step_seconds
        and observed[index][1] != observed[index - 1][1]
        for index in range(1, len(observed))
    )
    return {
        "expectedAlignedBuckets": len(stamps),
        "observedAlignedBuckets": len(observed),
        "alignedCoveragePercent": 100 * len(observed) / len(stamps),
        "distinctObservedValues": distinct,
        "changedAdjacentPairs": changes,
        "observedMinimum": float(min(v for _, v in observed)) if observed else None,
        "observedMaximum": float(max(v for _, v in observed)) if observed else None,
        "observation": (
            "no_aligned_observations" if not observed else
            "insufficient_observations" if len(observed) == 1 else
            "varied_during_interval" if distinct > 1 else
            "constant_in_observed_buckets"
        ),
    }


def parameter_run_audit(
    observations: dict[str, dict[int, float]], parameter: str, *,
    step_seconds: int, minimum_minutes: int = DEFAULT_MINIMUM_MINUTES,
    max_runs: int = DEFAULT_MAX_RUNS,
) -> dict[str, Any]:
    """Describe run frequency and overlap with other parameters, not causation."""
    if parameter not in FORECAST_PARAMETERS:
        raise ValueError("Unknown parameter")
    if step_seconds not in SUPPORTED_STEPS:
        raise ValueError("Unsupported observation cadence")
    if (type(minimum_minutes) is not int or minimum_minutes <= 0
            or minimum_minutes * 60 % step_seconds):
        raise ValueError("Minimum run duration must be a positive cadence multiple")
    if type(max_runs) is not int or not (1 <= max_runs <= 100):
        raise ValueError("max_runs must be between 1 and 100")
    values = observations.get(parameter, {})
    runs = constant_runs(values, step_seconds=step_seconds)
    needed = minimum_minutes * 60 // step_seconds
    flagged = [run for run in runs if run["buckets"] >= needed]
    observed_count = sum(run["buckets"] for run in runs)
    flagged_buckets = sum(run["buckets"] for run in flagged)
    # Only the origin at which a *completed* run reaches the threshold is
    # flagged. Future observations cannot affect an earlier origin's flag.
    past_flagged = sum(run["buckets"] - needed + 1 for run in flagged)
    top = sorted(flagged, key=lambda run: (-run["buckets"], run["start"]))[:max_runs]
    details = []
    for run in top:
        details.append({
            "startSourceLocalLabel": from_epoch(run["start"]).isoformat(),
            "endSourceLocalLabel": from_epoch(run["end"]).isoformat(),
            "acceptedAggregatedValueUnverifiedUnit": run["value"],
            "identicalBuckets": run["buckets"],
            "sampleCoverageMinutes": run["buckets"] * step_seconds // 60,
            "elapsedBetweenFirstAndLastMinutes": (run["end"] - run["start"]) // 60,
            "otherParametersAtSameTimestamps": {
                other: _coobserved_interval(
                    observations.get(other, {}), start=run["start"],
                    end=run["end"], step_seconds=step_seconds,
                )
                for other in FORECAST_PARAMETERS if other != parameter
            },
        })
    return {
        "status": "observed_unverified" if observed_count else "missing_observations",
        "minimumConstantRunMinutes": minimum_minutes,
        "observedBuckets": observed_count,
        "allRunsIncludingSingleReadings": len(runs),
        "longConstantRuns": len(flagged),
        "longRunBuckets": flagged_buckets,
        "longRunBucketFractionOfObserved": flagged_buckets / observed_count if observed_count else None,
        "pastOnlyFlaggedOrigins": past_flagged,
        "pastOnlyFlaggedOriginFractionOfObserved": past_flagged / observed_count if observed_count else None,
        "longestRunSampleCoverageMinutes": max((r["buckets"] for r in runs), default=0) * step_seconds // 60,
        "topRuns": details,
        "topRunsTruncated": len(flagged) > max_runs,
    }


def audit_coverage_runs(
    coverage: dict, source: dict[str, dict[int, float]],
    target: dict[str, dict[int, float]], *,
    source_id: str, target_id: str,
    source_sha256: str, target_sha256: str, step_seconds: int,
    minimum_minutes: int = DEFAULT_MINIMUM_MINUTES,
    max_runs: int = DEFAULT_MAX_RUNS,
    source_loader_audit: dict | None = None,
    target_loader_audit: dict | None = None,
) -> dict[str, Any]:
    """Tie the interval audit to an existing, immutable coverage dataset identity."""
    if (coverage.get("schemaVersion") != COVERAGE_SCHEMA
            or coverage.get("researchOnly") is not True
            or coverage.get("deploymentEligible") is not False):
        raise ValueError("Expected a research-only forecast coverage audit")
    if (step_seconds not in SUPPORTED_STEPS
            or coverage.get("derivedFrom", {}).get("historyIntervalMinutes") != step_seconds // 60):
        raise ValueError("Coverage cadence differs from the loaded observations")
    if source_id == target_id or source_sha256 == target_sha256:
        raise ValueError("Source and target datasets must be distinct")
    provenance = coverage.get("provenance", {})
    measurements = coverage.get("measurements", {})
    for label, data, identity, digest, loader in (
        ("source", source, source_id, source_sha256, source_loader_audit),
        ("target", target, target_id, target_sha256, target_loader_audit),
    ):
        expected = provenance.get(label, {})
        if (not isinstance(digest, str) or len(digest) != 64
                or expected.get("pondId") != identity or expected.get("sha256") != digest):
            raise ValueError(f"{label} identifier or dataset SHA256 mismatch")
        if loader is not None and expected.get("loaderAudit") != loader:
            raise ValueError(f"{label} loader audit mismatch")
        if (not isinstance(measurements.get(label), dict)
                or set(measurements[label]) != set(FORECAST_PARAMETERS)):
            raise ValueError(f"{label} coverage measurements missing")
        for parameter in FORECAST_PARAMETERS:
            if measurements[label][parameter] != measurement_audit(
                data.get(parameter, {}), step_seconds=step_seconds
            ):
                raise ValueError(f"{label} {parameter} measurement summary differs from coverage audit")

    return {
        "schemaVersion": SCHEMA_VERSION,
        "researchOnly": True,
        "deploymentEligible": False,
        "minimumConstantRunMinutes": minimum_minutes,
        "maxReportedRunsPerParameter": max_runs,
        "provenance": {
            "source": {"pondId": source_id, "sha256": source_sha256},
            "target": {"pondId": target_id, "sha256": target_sha256},
            "sourceLocalTimestampsNotVerifiedUtc": True,
            "physicalUnitsAndCalibrationUnverified": True,
        },
        "results": {
            label: {
                parameter: parameter_run_audit(
                    data, parameter, step_seconds=step_seconds,
                    minimum_minutes=minimum_minutes, max_runs=max_runs,
                )
                for parameter in FORECAST_PARAMETERS
            }
            for label, data in (("source", source), ("target", target))
        },
        "limitations": [
            "These are accepted aggregated buckets, not original sensor packets.",
            "An exact repeated reading may reflect resolution, quantization or real stability.",
            "Long constant runs are screening signals, never proof of sensor failure.",
            "Co-observed parameter variation is descriptive; it does not establish cause or sensor independence.",
            "Source-local time labels do not verify timezone, UTC alignment or clock accuracy.",
            "The Kaggle DO header says g/ml; numeric values must not be assumed to be verified mg/L.",
            "Target holdouts are already inspected; this report must not alter model selection.",
            "No sensor data is filtered, imputed, or changed; no model is trained or deployed.",
        ],
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Read-only timestamp-aligned constant-value sensor audit")
    parser.add_argument("--dataset", choices=("kaggle", "hourly"), required=True)
    parser.add_argument("--input", type=Path, help="Kaggle ZIP")
    parser.add_argument("--source", type=Path, help="Source hourly CSV")
    parser.add_argument("--target", type=Path, help="Target hourly CSV")
    parser.add_argument("--coverage", type=Path, required=True, help="Existing matching coverage JSON")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--minimum-minutes", type=int, default=DEFAULT_MINIMUM_MINUTES)
    parser.add_argument("--max-runs", type=int, default=DEFAULT_MAX_RUNS)
    args = parser.parse_args(argv)
    try:
        if args.dataset == "kaggle":
            if args.input is None or args.source is not None or args.target is not None:
                raise ValueError("Kaggle requires --input only")
        elif args.input is not None or args.source is None or args.target is None:
            raise ValueError("Hourly requires --source and --target only")
        if any(args.output.resolve() == path.resolve() for path in
               (args.coverage, args.input, args.source, args.target) if path is not None):
            raise ValueError("Output must not overwrite a dataset or an existing coverage audit")
        coverage = json.loads(args.coverage.read_text(encoding="utf-8"))
        coverage_sha = _checksum(args.coverage)
        if args.dataset == "kaggle":
            source_id = coverage["provenance"]["source"]["pondId"]
            target_id = coverage["provenance"]["target"]["pondId"]
            if (not isinstance(source_id, str) or not isinstance(target_id, str)
                    or not source_id.endswith(".csv") or not target_id.endswith(".csv")
                    or source_id == target_id):
                raise ValueError("Kaggle requires distinct CSV member identities")
            source_sha256 = _checksum(args.input, source_id)
            target_sha256 = _checksum(args.input, target_id)
            source, source_loader = load_kaggle(args.input, source_id)
            target, target_loader = load_kaggle(args.input, target_id)
            step_seconds = 300
        else:
            source_id, target_id = str(args.source.resolve()), str(args.target.resolve())
            source_sha256, target_sha256 = _checksum(args.source), _checksum(args.target)
            source, source_loader = load_monteria(args.source)
            target, target_loader = load_monteria(args.target)
            step_seconds = 3600
        report = audit_coverage_runs(
            coverage, source, target, source_id=source_id, target_id=target_id,
            source_sha256=source_sha256, target_sha256=target_sha256,
            step_seconds=step_seconds, minimum_minutes=args.minimum_minutes,
            max_runs=args.max_runs, source_loader_audit=source_loader,
            target_loader_audit=target_loader,
        )
        report["provenance"]["coverageSha256"] = coverage_sha
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        parser.error(str(error))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for parameter in FORECAST_PARAMETERS:
        for side in ("source", "target"):
            result = report["results"][side][parameter]
            fraction = result["longRunBucketFractionOfObserved"]
            text = "unavailable" if fraction is None else f"{100 * fraction:.1f}%"
            print(f"{side} {parameter}: long runs={result['longConstantRuns']}, "
                  f"long-run buckets={text}, "
                  f"longest={result['longestRunSampleCoverageMinutes']} minutes")
    print(f"Research constant-run audit: {args.output}")
    print("RESEARCH ONLY: constant runs do not diagnose sensors or authorize model use")


if __name__ == "__main__":
    main()
