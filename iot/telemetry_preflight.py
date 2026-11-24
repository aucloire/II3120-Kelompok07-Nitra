"""Read-only telemetry quality diagnostics for Nitrá's existing monitoring API.

This tool NEVER executes a research model or writes a prediction to the backend.
The history endpoint now includes per-reading source identity. A matching
identity establishes consistency of recorded metadata, not physical sensor
provenance or approval to deploy a research model.
"""

import argparse
import json
import math
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import quote

import httpx

from iot.simulator.send_readings import validate_base_url, validate_identifier

PARAMETERS = ("DO", "PH", "TEMPERATURE", "SALINITY")
UNITS = {"DO": "mg/L", "PH": None, "TEMPERATURE": "°C", "SALINITY": "ppt"}
ENGINEERING_RANGES = {
    "DO": (0.0, 40.0), "PH": (0.0, 14.0),
    "TEMPERATURE": (-5.0, 60.0), "SALINITY": (0.0, 70.0),
}
# Screening heuristics, NOT safe biological limits or calibrated sensor errors.
RATE_LIMITS_PER_HOUR = {"DO": 12.0, "PH": 2.0, "TEMPERATURE": 12.0, "SALINITY": 20.0}
TOKEN_ENV = "NITRA_MONITORING_TOKEN"
HISTORY_POINTS = 6
CONTEXT_MINUTES = 180
FLATLINE_MINUTES = 180
HORIZON_MINUTES = 60


class PreflightError(Exception):
    """An error safe to print without leaking credentials or response bodies."""


@dataclass(frozen=True)
class Reading:
    at: datetime
    value: float
    unit: str | None
    source: str
    source_id: str | None
    identity_well_formed: bool
    validation: str


def _parse_timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("recordedAt must be an ISO 8601 string")
    try:
        at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("recordedAt must be ISO 8601") from exc
    if at.tzinfo is None or at.utcoffset() is None:
        raise ValueError("recordedAt must include a timezone offset")
    return at.astimezone(timezone.utc)


def _parse_history(rows: object, parameter: str) -> list[Reading]:
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError("Unexpected monitoring history response")
    parsed = []
    for row in rows:
        if not isinstance(row, dict) or row.get("parameterCode") != parameter:
            raise ValueError("Unexpected parameter or row structure in monitoring history")
        value = row.get("value")
        if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
            raise ValueError("Monitoring history contains a non-finite/non-numeric measurement")
        if row.get("sourceType") not in ("iot", "simulation", "manual"):
            raise ValueError("Unexpected sourceType in monitoring history")
        if row.get("validationStatus") not in ("valid", "invalid", "pending"):
            raise ValueError("Unexpected validationStatus in monitoring history")
        if row.get("unit") is not None and not isinstance(row.get("unit"), str):
            raise ValueError("Unexpected measurement unit in monitoring history")
        if not isinstance(row.get("readingId"), str) or not row["readingId"]:
            raise ValueError("Monitoring history is missing readingId")
        device_id = row.get("deviceId")
        source_identifier = row.get("sourceIdentifier")
        if any(v is not None and not isinstance(v, str) for v in (device_id, source_identifier)):
            raise ValueError("Monitoring history has an invalid source identity type")
        source_id = device_id if row["sourceType"] == "iot" else source_identifier
        conflicting_id = source_identifier if row["sourceType"] == "iot" else device_id
        parsed.append(Reading(
            at=_parse_timestamp(row.get("recordedAt")),
            value=float(value),
            unit=row["unit"],
            source=row["sourceType"],
            source_id=(source_id.strip() or None) if source_id else None,
            identity_well_formed=conflicting_id is None,
            validation=row["validationStatus"],
        ))
    return sorted(parsed, key=lambda r: r.at, reverse=True)


def _slots(rows: list[Reading], latest: datetime, step: timedelta, count: int, tolerance: timedelta) -> list[Reading | None]:
    """Match each expected historical slot at most once (tolerance < cadence/2)."""
    slots: list[Reading | None] = []
    for i in range(count):
        expected = latest - i * step
        candidates = [r for r in rows if abs(r.at - expected) <= tolerance]
        slots.append(min(candidates, key=lambda r: abs(r.at - expected)) if candidates else None)
    return slots


def _diagnose_trend(points: list[Reading | None], parameter: str, step: timedelta, tolerance: timedelta) -> tuple[int, int]:
    """Inspect only consecutive buckets, not across missing intervals."""
    longest = 0
    current_start: datetime | None = None
    previous: Reading | None = None
    spikes = 0
    for reading in reversed(points):
        if reading is None:
            previous, current_start = None, None
            continue
        if previous is None or abs((reading.at - previous.at) - step) > 2 * tolerance:
            current_start = reading.at
        else:
            hours = (reading.at - previous.at).total_seconds() / 3600
            if hours > 0 and abs(reading.value - previous.value) / hours > RATE_LIMITS_PER_HOUR[parameter]:
                spikes += 1
            if reading.value != previous.value:
                current_start = reading.at
        if current_start is not None:
            longest = max(longest, int((reading.at - current_start).total_seconds() / 60))
        previous = reading
    return longest, spikes


def evaluate_history(
    rows: object,
    parameter: str,
    *,
    as_of: datetime,
    interval_minutes: int,
    max_age_minutes: int,
    tolerance_seconds: int,
    expected_source_type: str | None = None,
    expected_source_id: str | None = None,
) -> dict:
    """Return input quality; never return operational model eligibility."""
    if parameter not in PARAMETERS:
        raise ValueError("Unknown water-quality parameter")
    if (expected_source_type is None) != (expected_source_id is None):
        raise ValueError("expected_source_type and expected_source_id must be provided together")
    if expected_source_type is not None:
        if expected_source_type not in ("iot", "simulation", "manual"):
            raise ValueError("Invalid expected_source_type")
        validate_identifier(expected_source_id, 32 if expected_source_type == "iot" else 80, "Expected source ID")
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    if interval_minutes not in (5, 60):
        raise ValueError("interval_minutes must be 5 or 60")
    if not 1 <= max_age_minutes <= 1440:
        raise ValueError("max_age_minutes must be between 1 and 1440")
    if not 0 <= tolerance_seconds < interval_minutes * 30:
        raise ValueError("tolerance_seconds must be less than half the expected cadence")

    current = as_of.astimezone(timezone.utc)
    step = timedelta(minutes=interval_minutes)
    tolerance = timedelta(seconds=tolerance_seconds)
    coverage_span_minutes = max(CONTEXT_MINUTES, (HISTORY_POINTS - 1) * interval_minutes)
    context_count = coverage_span_minutes // interval_minutes + 1
    severe: set[str] = set()
    cautions: set[str] = set()
    observed = _parse_history(rows, parameter)
    latest_at = observed[0].at if observed else None
    summary = {
        "parameterCode": parameter,
        "expectedIntervalMinutes": interval_minutes,
        "requiredHistoryPoints": HISTORY_POINTS,
        "matchedHistoryPoints": 0,
        "contextCoverage": 0.0,
        "latestRecordedAt": latest_at.isoformat() if latest_at else None,
        "ageMinutes": None,
        "longestConstantRunMinutes": 0,
        "suspectedSpikes": 0,
        "sourceTypes": sorted({r.source for r in observed}),
        "sourceIds": [],
        "sourceIdentityAvailable": False,
        "sourceIdentityConsistent": False,
        "sourceIdentityMatchesExpected": None,
        "sourceIdentityVerified": False,  # Recorded IDs cannot prove physical sensor provenance.
        "unitContract": UNITS[parameter],
    }
    if not observed:
        severe.add("NO_READINGS")
    else:
        assert latest_at is not None
        age = (current - latest_at).total_seconds() / 60
        summary["ageMinutes"] = round(age, 3)
        if age > max_age_minutes:
            severe.add("STALE_READING")
        if age < -1:
            severe.add("FUTURE_READING")
        slots = _slots(observed, latest_at, step, context_count, tolerance)
        essential = slots[:HISTORY_POINTS]
        matched = sum(r is not None for r in essential)
        summary["matchedHistoryPoints"] = matched
        summary["contextCoverage"] = round(sum(r is not None for r in slots) / context_count, 4)
        if matched != HISTORY_POINTS:
            severe.add("MISSING_REQUIRED_HISTORY")
        if summary["contextCoverage"] < 0.8:
            cautions.add("CONTEXT_INCOMPLETE")
        # Only recent context readings are relevant to the current preflight.
        context_start = latest_at - timedelta(minutes=coverage_span_minutes) - tolerance
        context = [r for r in observed if r.at >= context_start]
        times = [r.at for r in context]
        if len(times) != len(set(times)):
            severe.add("DUPLICATE_TIMESTAMP")
        if any(r.unit != UNITS[parameter] for r in context):
            severe.add("UNIT_MISMATCH")
        if any(r.validation != "valid" for r in context):
            severe.add("INVALID_OR_PENDING_READING")
        lower, upper = ENGINEERING_RANGES[parameter]
        if any(not lower <= r.value <= upper for r in context):
            severe.add("OUTSIDE_ENGINEERING_RANGE")
        if len({r.source for r in context}) > 1:
            severe.add("MIXED_SOURCE_TYPES")
        if any(not r.identity_well_formed for r in context):
            severe.add("MALFORMED_SOURCE_IDENTITY")
        has_id = bool(context) and all(r.source_id is not None for r in context)
        identities = {(r.source, r.source_id) for r in context if r.source_id is not None}
        consistent = has_id and len(identities) == 1
        summary["sourceIds"] = sorted({r.source_id for r in context if r.source_id is not None})
        summary["sourceIdentityAvailable"] = has_id
        summary["sourceIdentityConsistent"] = consistent
        if not has_id:
            cautions.add("SOURCE_IDENTITY_UNAVAILABLE")
        elif not consistent:
            severe.add("MIXED_SOURCE_IDENTITIES")
        if expected_source_type is not None:
            if not has_id:
                cautions.add("EXPECTED_SOURCE_ID_UNCHECKABLE")
            else:
                matches = consistent and identities == {(expected_source_type, expected_source_id)}
                summary["sourceIdentityMatchesExpected"] = matches
                if not matches:
                    severe.add("EXPECTED_SOURCE_ID_MISMATCH")
        chronological = sorted(context, key=lambda reading: reading.at)
        if any(
            (right.at - left.at).total_seconds() < step.total_seconds() - tolerance_seconds
            for left, right in zip(chronological, chronological[1:])
        ):
            severe.add("CADENCE_MISMATCH")
        longest, spikes = _diagnose_trend(slots, parameter, step, tolerance)
        summary["longestConstantRunMinutes"] = longest
        summary["suspectedSpikes"] = spikes
        if longest >= FLATLINE_MINUTES:
            cautions.add("SUSPECTED_FLATLINE")
        if spikes:
            cautions.add("SUSPECTED_SPIKE")
        if any(r.source == "simulation" for r in context):
            cautions.add("SIMULATION_SOURCE")
        if any(r.source == "manual" for r in context):
            cautions.add("MANUAL_SOURCE")

    if not observed:
        cautions.add("SOURCE_IDENTITY_UNAVAILABLE")
    # The API's source ID is attributable metadata, not calibration/physical attestation.
    # In particular, input `ready` must not imply model deployment eligibility.
    reasons = sorted(severe | cautions)
    summary.update({
        "inputStatus": "unavailable" if severe else "degraded" if cautions else "ready",
        "reasonCodes": reasons,
        "predictionStatus": "unavailable",
        "deploymentEligible": False,
    })
    return summary


def history_url(base_url: str, pond_id: str) -> str:
    validate_identifier(pond_id, 32, "Pond ID")
    return f"{validate_base_url(base_url)}/api/v1/ponds/{quote(pond_id, safe='')}/readings"


def fetch_history(client: httpx.Client, url: str, parameter: str, token: str) -> list:
    if not token.strip():
        raise PreflightError(f"Set {TOKEN_ENV} to a valid operator/manager Bearer access token")
    try:
        response = client.get(url, params={"parameterCode": parameter, "limit": 100},
                              headers={"Authorization": f"Bearer {token}"})
    except httpx.RequestError as exc:
        raise PreflightError("Monitoring API could not be reached (no retries performed)") from exc
    if response.status_code != 200:
        raise PreflightError(f"Monitoring history request failed: HTTP {response.status_code}")
    try:
        result = response.json()
    except ValueError as exc:
        raise PreflightError("Monitoring API returned invalid JSON") from exc
    if not isinstance(result, dict) or not isinstance(result.get("readings"), list):
        raise PreflightError("Monitoring API returned unexpected history structure")
    return result["readings"]


def run_preflight(
    *,
    base_url: str,
    pond_id: str,
    parameters: tuple[str, ...],
    token: str,
    interval_minutes: int = 5,
    max_age_minutes: int = 15,
    tolerance_seconds: int = 60,
    timeout_seconds: float = 5.0,
    expected_source_type: str | None = None,
    expected_source_id: str | None = None,
    as_of: datetime | None = None,
    client_factory: Callable[..., httpx.Client] = httpx.Client,
) -> dict:
    url = history_url(base_url, pond_id)
    if not parameters or len(parameters) != len(set(parameters)) or any(p not in PARAMETERS for p in parameters):
        raise ValueError("Invalid or duplicate parameter selection")
    if not math.isfinite(timeout_seconds) or not 0.5 <= timeout_seconds <= 30:
        raise ValueError("timeout_seconds must be between 0.5 and 30")
    if not token.strip():
        raise PreflightError(f"Set {TOKEN_ENV} to a valid operator/manager Bearer access token")
    current = as_of or datetime.now(timezone.utc)
    # Validate arguments before making any authenticated GET request.
    evaluate_history([], parameters[0], as_of=current, interval_minutes=interval_minutes,
                     max_age_minutes=max_age_minutes, tolerance_seconds=tolerance_seconds,
                     expected_source_type=expected_source_type, expected_source_id=expected_source_id)
    results: dict[str, dict] = {}
    with client_factory(timeout=timeout_seconds, follow_redirects=False, trust_env=False) as client:
        for parameter in parameters:
            records = fetch_history(client, url, parameter, token)
            try:
                results[parameter] = evaluate_history(
                    records, parameter, as_of=current, interval_minutes=interval_minutes,
                    max_age_minutes=max_age_minutes, tolerance_seconds=tolerance_seconds,
                    expected_source_type=expected_source_type, expected_source_id=expected_source_id,
                )
            except ValueError as exc:
                raise PreflightError(f"Malformed {parameter} history: {exc}") from exc
    return {
        "schemaVersion": "nitra-telemetry-preflight-v2",
        "pondId": pond_id,
        "evaluatedAt": current.astimezone(timezone.utc).isoformat(),
        "horizonMinutes": HORIZON_MINUTES,
        "researchOnly": True,
        "predictionStatus": "unavailable",
        "deploymentEligible": False,
        "deploymentBlockers": ["NO_APPROVED_OPERATIONAL_MODEL", "PHYSICAL_SENSOR_PROVENANCE_NOT_VERIFIED"],
        "parameters": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only Nitrá IoT telemetry preflight (never deploys AI)")
    parser.add_argument("--base-url", default="http://localhost:8002")
    parser.add_argument("--pond-id", default="P001")
    parser.add_argument("--parameter", choices=("ALL", *PARAMETERS), default="ALL")
    parser.add_argument("--interval-minutes", type=int, choices=(5, 60), default=5)
    parser.add_argument("--max-age-minutes", type=int, default=15)
    parser.add_argument("--tolerance-seconds", type=int, default=60)
    parser.add_argument("--expected-source-type", choices=("iot", "simulation", "manual"))
    parser.add_argument("--expected-source-id")
    parser.add_argument("--timeout-seconds", type=float, default=5.0)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        parameters = PARAMETERS if args.parameter == "ALL" else (args.parameter,)
        result = run_preflight(
            base_url=args.base_url, pond_id=args.pond_id, parameters=parameters,
            token=os.getenv(TOKEN_ENV, ""), interval_minutes=args.interval_minutes,
            max_age_minutes=args.max_age_minutes, tolerance_seconds=args.tolerance_seconds,
            timeout_seconds=args.timeout_seconds,
            expected_source_type=args.expected_source_type,
            expected_source_id=args.expected_source_id,
        )
        for parameter, entry in result["parameters"].items():
            print(f"{parameter}: {entry['inputStatus']} — {', '.join(entry['reasonCodes'])}")
        if args.output is not None:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"Read-only report: {args.output}")
        else:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        print("PREDICTION UNAVAILABLE: no approved model or independently verified physical provenance")
        return 0
    except (ValueError, PreflightError) as exc:
        print(f"PREFLIGHT ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
