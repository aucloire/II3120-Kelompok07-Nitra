"""Offline input-quality gate for Nitrá research data, NOT model deployment approval.

All timestamps in this module are source-local wall-clock labels. It deliberately
performs no UTC conversion, biological safety assessment or unit conversion.
"""

import argparse
import json
import math
import re
from datetime import datetime, timedelta
from pathlib import Path

from ai.forecasting.experiment import PLAUSIBLE_RANGES, load_kaggle, load_monteria
from ai.forecasting.export_research import sha256
from ai.forecasting.features import HISTORY_POINTS, from_epoch

SCHEMA_VERSION = "nitra-input-quality-v1"
# Engineering screening heuristics on the ORIGINAL source scale, not species limits.
DEFAULT_RATE_LIMITS_PER_HOUR = {
    "DO": 12.0,
    "PH": 2.0,
    "TEMPERATURE": 12.0,
    "SALINITY": 20.0,
}
ENGINEERING_RANGES = {**PLAUSIBLE_RANGES, "SALINITY": (0.0, 100.0)}
EXPECTED_UNITS = {"DO": "mg/L", "PH": "unitless", "TEMPERATURE": "°C", "SALINITY": "ppt"}
VALID_INTERVALS = {5, 60}


def _source_clock(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Timestamp must be an ISO source-local string")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})?", value):
        raise ValueError("Timestamp must include an explicit hour and minute")
    try:
        timestamp = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("Invalid ISO source-local timestamp") from exc
    if timestamp.tzinfo is not None or timestamp.utcoffset() is not None:
        raise ValueError("This offline gate accepts source-local naive timestamps only")
    return timestamp


def _reason(code: str, severity: str, message: str) -> dict:
    return {"code": code, "severity": severity, "message": message}


def _run_stats(rows: list[tuple[datetime, float]], interval: timedelta) -> tuple[int, datetime | None]:
    """Return longest exact-value consecutive run, measured by point count."""
    longest = 0
    latest_flagged_start = None
    start = None
    run = 0
    previous = None
    for stamp, value in rows:
        if previous and stamp - previous[0] == interval and value == previous[1]:
            run += 1
        else:
            start = stamp
            run = 1
        if run > longest:
            longest = run
            latest_flagged_start = start
        previous = (stamp, value)
    return longest, latest_flagged_start


def assess_readiness(
    parameter: str,
    observations: list[dict],
    *,
    as_of_source_local: str,
    interval_minutes: int,
    source_id: str,
    source_unit: str,
    unit_verified: bool = False,
    time_basis_verified: bool = False,
    verified_time_zone: str | None = None,
    max_age_minutes: int | None = None,
    context_minutes: int = 300,
    flatline_minutes: int = 180,
    max_change_per_hour: float | None = None,
) -> dict:
    """Assess historical sensor-input integrity without predicting or altering data.

    `ready` asserts only that these screening rules passed. It is NOT a claim
    that the measurement, source metadata or model is valid for live operation.
    """
    if parameter not in ENGINEERING_RANGES:
        raise ValueError("Unknown parameter")
    if interval_minutes not in VALID_INTERVALS:
        raise ValueError("Only the supported 5- and 60-minute research cadences are allowed")
    if not isinstance(context_minutes, int) or context_minutes < (HISTORY_POINTS - 1) * interval_minutes:
        raise ValueError("Context must include all six historical input points")
    if not isinstance(flatline_minutes, int) or flatline_minutes < interval_minutes or flatline_minutes > context_minutes:
        raise ValueError("Flatline duration must fit within the context window")
    if max_age_minutes is None:
        max_age_minutes = min(60, max(2 * interval_minutes, 10))
    if not isinstance(max_age_minutes, (int, float)) or not 0 < max_age_minutes <= 60:
        raise ValueError("Freshness maximum must be in (0, 60] minutes")
    if max_change_per_hour is None:
        max_change_per_hour = DEFAULT_RATE_LIMITS_PER_HOUR[parameter]
    if isinstance(max_change_per_hour, bool) or not isinstance(max_change_per_hour, (int, float)) or not math.isfinite(max_change_per_hour) or max_change_per_hour <= 0:
        raise ValueError("Rate-change screening limit must be positive and finite")
    if not isinstance(unit_verified, bool) or not isinstance(time_basis_verified, bool):
        raise ValueError("Verification flags must be booleans")
    if not isinstance(observations, list):
        raise ValueError("Observations must be a list")

    as_of = _source_clock(as_of_source_local)
    interval = timedelta(minutes=interval_minutes)
    reasons = []
    blockers = []
    degradations = []

    def flag(code: str, severity: str, message: str) -> None:
        reasons.append(_reason(code, severity, message))
        (blockers if severity == "unavailable" else degradations).append(code)

    if not isinstance(source_id, str) or not source_id.strip():
        flag("SOURCE_ID_MISSING", "unavailable", "A source identifier is required")
    if not isinstance(source_unit, str) or not source_unit.strip():
        flag("SOURCE_UNIT_MISSING", "unavailable", "The declared source unit is required")
    elif unit_verified and source_unit != EXPECTED_UNITS[parameter]:
        flag("UNIT_MISMATCH", "unavailable", "Verified unit does not match Nitrá's expected unit")
    elif not unit_verified:
        flag("UNIT_UNVERIFIED", "degraded", "Source unit has not been independently verified")
    if time_basis_verified:
        if not isinstance(verified_time_zone, str) or not verified_time_zone.strip():
            flag("TIME_ZONE_MISSING", "unavailable", "A verified source time zone must be named")
    else:
        flag("TIME_BASIS_UNVERIFIED", "degraded", "Source-local time has no verified time zone")

    rows = []
    earlier = None
    lower, upper = ENGINEERING_RANGES[parameter]
    for item in observations:
        if not isinstance(item, dict) or "timestamp" not in item or "value" not in item:
            flag("INVALID_OBSERVATION", "unavailable", "An observation lacks timestamp or value")
            break
        try:
            stamp = _source_clock(item["timestamp"])
        except ValueError:
            flag("INVALID_TIMESTAMP", "unavailable", "An observation has an invalid source-local time")
            break
        raw = item["value"]
        if isinstance(raw, (bool, str)) or not isinstance(raw, (int, float)):
            flag("INVALID_VALUE", "unavailable", "Observation value is not a numeric scalar")
            break
        value = float(raw)
        if not math.isfinite(value) or not lower <= value <= upper:
            flag("VALUE_OUT_OF_RANGE", "unavailable", "Observation fails engineering plausibility bounds")
            break
        if earlier is not None and stamp <= earlier:
            flag("TIMESTAMP_NOT_STRICTLY_INCREASING", "unavailable", "Input has duplicate or unordered timestamps")
            break
        if stamp > as_of:
            flag("FUTURE_OBSERVATION", "unavailable", "Input includes data after the as-of timestamp")
            break
        earlier = stamp
        # The loader feeds only the inspection window, so do not silently drop rows.
        rows.append((stamp, value))

    newest = rows[-1][0] if rows else None
    age_minutes = (as_of - newest).total_seconds() / 60 if newest else None
    if newest is None:
        flag("NO_READINGS", "unavailable", "No valid observations are present")
    elif age_minutes is not None and age_minutes > max_age_minutes:
        flag("STALE_READING", "unavailable", "Latest measurement exceeds the freshness budget")

    lookup = dict(rows)
    required_stamps = [newest - interval * offset for offset in range(HISTORY_POINTS)] if newest else []
    missing_history = [t for t in required_stamps if t not in lookup]
    if missing_history:
        flag("MISSING_HISTORY", "unavailable", "Six exactly spaced input measurements are required")

    context_count = context_minutes // interval_minutes + 1
    context_end = newest
    expected_context = (
        [context_end - interval * offset for offset in range(context_count)] if context_end else []
    )
    available_context = sum(t in lookup for t in expected_context)
    context_coverage = available_context / context_count if expected_context else None
    if context_coverage is not None and context_coverage < 0.90:
        flag("SPARSE_CONTEXT", "degraded", "Less than 90% of expected context intervals are present")

    # Evaluate only recent context; a flatline months ago is not a current signal.
    recent_start = newest - timedelta(minutes=context_minutes) if newest else None
    recent = [(t, v) for t, v in rows if recent_start is not None and t >= recent_start]
    longest, flatline_start = _run_stats(recent, interval)
    flatline_span_minutes = max(0, longest - 1) * interval_minutes
    if flatline_span_minutes >= flatline_minutes:
        flag("SUSPECTED_FLATLINE", "degraded", "Unchanged consecutive measurements may indicate a stalled sensor")

    spikes = 0
    max_observed_change_per_hour = 0.0
    for (first_t, first_v), (second_t, second_v) in zip(recent, recent[1:]):
        if second_t - first_t != interval:
            continue
        change = abs(second_v - first_v) * 60 / interval_minutes
        max_observed_change_per_hour = max(max_observed_change_per_hour, change)
        if change > max_change_per_hour:
            spikes += 1
    if spikes:
        flag("SUSPECTED_SPIKE", "degraded", "Consecutive values exceed a heuristic source-scale rate limit")

    status = "unavailable" if blockers else "degraded" if degradations else "ready"
    return {
        "schemaVersion": SCHEMA_VERSION,
        "status": status,
        "inputQualityReady": status == "ready",
        "researchOnly": True,
        "deploymentEligible": False,
        "modelValidationPassed": False,
        "parameterCode": parameter,
        "asOfSourceLocal": as_of.isoformat(timespec="seconds"),
        "source": {
            "sourceId": source_id,
            "unitDeclared": source_unit,
            "unitVerified": unit_verified,
            "expectedUnit": EXPECTED_UNITS[parameter],
            "timeBasisVerified": time_basis_verified,
            "verifiedTimeZone": verified_time_zone,
            "timestampSemantics": "naive_source_local_not_utc",
        },
        "screening": {
            "intervalMinutes": interval_minutes,
            "historyPointsRequired": HISTORY_POINTS,
            "lastReadingSourceLocal": newest.isoformat(timespec="seconds") if newest else None,
            "lastReadingAgeMinutes": age_minutes,
            "maxAgeMinutes": max_age_minutes,
            "missingHistoryPoints": len(missing_history),
            "contextMinutes": context_minutes,
            "expectedContextPoints": context_count,
            "availableContextPoints": available_context,
            "contextCoverage": context_coverage,
            "flatlineMinimumMinutes": flatline_minutes,
            "longestExactConstantRunPoints": longest,
            "longestExactConstantRunSpanMinutes": flatline_span_minutes,
            "longestExactConstantRunStartSourceLocal": (
                flatline_start.isoformat(timespec="seconds") if flatline_start else None
            ),
            "rateLimitPerHourSourceScale": max_change_per_hour,
            "largestAdjacentRatePerHourSourceScale": max_observed_change_per_hour,
            "rateLimitExceedances": spikes,
            "rawSensorDataAudited": False,
        },
        "reasons": reasons,
        "note": "Screening only; neither sensor calibration nor safe-water conditions are established.",
    }


def evaluate_dataset_at(
    dataset: str,
    path: Path,
    parameter: str,
    *,
    as_of_source_local: str | None = None,
    pond_file: str = "IoTPond3.csv",
    context_minutes: int = 300,
    flatline_minutes: int = 180,
    max_change_per_hour: float | None = None,
) -> dict:
    """Run source-local quality screening on the existing research loader output."""
    if dataset == "monteria":
        sources, loader_audit = load_monteria(path)
        interval = 60
        source_id = "Monteria_Hourly_Data"
        unit = "source_scale_unverified"
    elif dataset == "kaggle":
        sources, loader_audit = load_kaggle(path, pond_file)
        interval = 5
        source_id = f"Kaggle/{pond_file}"
        unit = "g/ml_header_unverified" if parameter == "DO" else "source_scale_unverified"
    else:
        raise ValueError("Unsupported research dataset")
    if parameter not in sources:
        raise ValueError("This research source does not contain the requested parameter")
    values = sources[parameter]
    if not values:
        raise ValueError("No valid values found for this parameter")
    as_of = _source_clock(as_of_source_local) if as_of_source_local else from_epoch(max(values))
    lookback_start = as_of - timedelta(minutes=context_minutes)
    # Include just the context interval. The full source is read once by the established loader.
    observations = [
        {"timestamp": from_epoch(ts).isoformat(timespec="seconds"), "value": value}
        for ts, value in sorted(values.items())
        if lookback_start <= from_epoch(ts) <= as_of
    ]
    report = assess_readiness(
        parameter,
        observations,
        as_of_source_local=as_of.isoformat(timespec="seconds"),
        interval_minutes=interval,
        source_id=source_id,
        source_unit=unit,
        context_minutes=context_minutes,
        flatline_minutes=flatline_minutes,
        max_change_per_hour=max_change_per_hour,
    )
    report["dataset"] = dataset
    report["sourceSha256"] = sha256(path)
    report["sourceMember"] = pond_file if dataset == "kaggle" else None
    report["sourceLoaderAudit"] = loader_audit
    report["warning"] = (
        "Aggregated and plausibility-filtered observations can conceal some raw sensor anomalies; "
        "verification flags intentionally remain false."
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline Nitrá input-quality gate; not live inference")
    parser.add_argument("--dataset", required=True, choices=["monteria", "kaggle"])
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--pond-file", default="IoTPond3.csv")
    parser.add_argument("--parameter", required=True, choices=["DO", "PH", "TEMPERATURE"])
    parser.add_argument("--as-of", help="Optional source-local ISO datetime; defaults to last valid source row")
    parser.add_argument("--context-minutes", type=int, default=300)
    parser.add_argument("--flatline-minutes", type=int, default=180)
    parser.add_argument("--max-change-per-hour", type=float)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = evaluate_dataset_at(
        args.dataset,
        args.input,
        args.parameter,
        as_of_source_local=args.as_of,
        pond_file=args.pond_file,
        context_minutes=args.context_minutes,
        flatline_minutes=args.flatline_minutes,
        max_change_per_hour=args.max_change_per_hour,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    labels = ", ".join(reason["code"] for reason in report["reasons"]) or "none"
    print(f"{args.dataset}/{report['source']['sourceId']} {args.parameter}: {report['status']}")
    print(f"  Input reasons: {labels}")
    print(f"  Context coverage: {report['screening']['contextCoverage']:.1%}; "
          f"constant run: {report['screening']['longestExactConstantRunSpanMinutes']} minutes; "
          f"spikes: {report['screening']['rateLimitExceedances']}")
    print(f"Research quality report: {args.output}")
    print("NOT LIVE: data-quality `ready` never establishes deployment eligibility")


if __name__ == "__main__":
    main()
