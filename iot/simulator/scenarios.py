"""Deterministic, synthetic water-quality scenarios for Nitrá demonstrations.

Two explicitly separate paths:
- preview (default): historical-looking JSON timeline; NEVER sends HTTP.
- send (--send): realtime observations with actual UTC measurement timestamps.

Neither path represents calibrated physical sensors or provides AI ground truth.
"""

import argparse
import json
import math
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import httpx

from iot.simulator.send_readings import (
    DEFAULT_BASE_URL,
    KEY_VARIABLE,
    IngestError,
    endpoint,
    post_reading,
    validate_identifier,
)

SCENARIOS = (
    "stable",
    "oxygen_decline",
    "oxygen_recovery",
    "sensor_dropout",
    "sensor_flatline",
    "sensor_out_of_range",
)


def generate_payload(
    scenario: str,
    source_id: str,
    recorded_at: datetime,
    sequence: int,
    count: int,
) -> dict:
    """Produce one tagged synthetic reading, no interpolation or hidden timestamps."""
    if scenario not in SCENARIOS:
        raise ValueError("Unknown scenario")
    validate_identifier(source_id, 80, "Source ID")
    if recorded_at.tzinfo is None or recorded_at.utcoffset() is None:
        raise ValueError("recorded_at requires a timezone offset")
    if not 1 <= count <= 1000 or not 0 <= sequence < count:
        raise ValueError("Invalid sequence or sample count")
    fraction = sequence / max(count - 1, 1)
    ripple = 0.08 * math.sin(sequence * 0.55)
    do = 6.20 + ripple
    ph = 7.55 + 0.06 * math.sin(sequence * 0.22)
    temperature = 28.4 + 0.25 * math.sin(sequence * 0.16)
    salinity = 20.1 + 0.12 * math.sin(sequence * 0.17)

    if scenario == "oxygen_decline":
        do = 6.6 - 4.1 * fraction + ripple
        ph -= 0.22 * fraction
        temperature += 1.4 * fraction
    elif scenario == "oxygen_recovery":
        # Illustrative recovery curve only; no aerator command is simulated.
        do = 2.5 + 3.7 * (1 - (1 - fraction) ** 2) + ripple
        temperature += 0.6 * (1 - fraction)
    elif scenario == "sensor_flatline":
        do = 5.08  # A suspect constant stream, NOT evidence that water is stable.
    elif scenario == "sensor_out_of_range" and sequence == count // 2:
        do = -1.0  # Schema-valid but engineering-range-invalid (backend marks invalid).

    values = (
        ("DO", round(do, 3), "mg/L"),
        ("PH", round(ph, 3), None),
        ("TEMPERATURE", round(temperature, 3), "°C"),
        ("SALINITY", round(salinity, 3), "ppt"),
    )
    # Missing DO is represented by an absent measurement, never a fabricated zero.
    if scenario == "sensor_dropout" and sequence % 9 in (4, 5):
        values = tuple(row for row in values if row[0] != "DO")
    return {
        "sourceType": "simulation",
        "sourceIdentifier": source_id,
        "recordedAt": recorded_at.isoformat(timespec="seconds"),
        "measurements": [
            {"parameterCode": name, "value": value, "unit": unit}
            for name, value, unit in values
        ],
    }


def _step_count(count: int, cadence_minutes: int) -> None:
    if not 1 <= count <= 1000:
        raise ValueError("count must be between 1 and 1000")
    if cadence_minutes not in (5, 60):
        raise ValueError("cadence_minutes must be 5 or 60")


def generate_preview(
    *,
    scenario: str,
    source_id: str = "SIM-001",
    count: int = 37,
    cadence_minutes: int = 5,
    as_of: datetime | None = None,
) -> dict:
    """Build a timeline ending at a nonfuture UTC slot, without HTTP or credentials."""
    _step_count(count, cadence_minutes)
    if scenario not in SCENARIOS:
        raise ValueError("Unknown scenario")
    validate_identifier(source_id, 80, "Source ID")
    current = datetime.now(timezone.utc)
    if as_of is None:
        latest = current.replace(second=0, microsecond=0)
        latest -= timedelta(minutes=latest.minute % cadence_minutes)
    else:
        if as_of.tzinfo is None or as_of.utcoffset() is None:
            raise ValueError("as_of must include a timezone offset")
        latest = as_of.astimezone(timezone.utc)
        if latest > current + timedelta(minutes=1):
            raise ValueError("preview end time may not be in the future")
    span = timedelta(minutes=cadence_minutes)
    samples = [
        generate_payload(scenario, source_id, latest - span * (count - 1 - i), i, count)
        for i in range(count)
    ]
    return {
        "schemaVersion": "nitra-synthetic-scenario-v1",
        "scenario": scenario,
        "synthetic": True,
        "replayOnly": True,
        "sourceType": "simulation",
        "sourceIdentifier": source_id,
        "cadenceMinutes": cadence_minutes,
        "measurementCount": count,
        "samples": samples,
        "disclaimer": "Synthetic demonstration; not physical sensor data or evidence of AI accuracy",
    }


def send_realtime(
    *,
    scenario: str,
    base_url: str = DEFAULT_BASE_URL,
    pond_id: str = "P001",
    source_id: str = "SIM-001",
    count: int = 3,
    interval_seconds: float = 300.0,
    timeout_seconds: float = 5.0,
    connect_retries: int = 2,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    sleep: Callable[[float], None] = time.sleep,
    client_factory: Callable[..., httpx.Client] = httpx.Client,
) -> list[str]:
    """Explicitly send simulated observations; timestamps come from send time.

    No fast-forward or historical backfill is permitted through this method.
    """
    url = endpoint(base_url, pond_id)
    if scenario not in SCENARIOS or not 1 <= count <= 1000:
        raise ValueError("Invalid scenario or count")
    if not math.isfinite(interval_seconds) or not 1 <= interval_seconds <= 3600:
        raise ValueError("interval_seconds must be between 1 and 3600")
    if not math.isfinite(timeout_seconds) or not 0.5 <= timeout_seconds <= 30:
        raise ValueError("timeout_seconds must be between 0.5 and 30")
    if not 0 <= connect_retries <= 5:
        raise ValueError("connect_retries must be 0–5")
    key = os.getenv(KEY_VARIABLE, "")
    if len(key) < 16:
        raise IngestError(f"Set {KEY_VARIABLE} to the matching backend source key (>=16 chars)")
    ids = []
    with client_factory(timeout=timeout_seconds, follow_redirects=False, trust_env=False) as client:
        for index in range(count):
            if index:
                sleep(interval_seconds)
            stamp = now()
            if stamp.tzinfo is None or stamp.utcoffset() is None:
                raise ValueError("Realtime clock must be timezone-aware")
            if abs((datetime.now(timezone.utc) - stamp.astimezone(timezone.utc)).total_seconds()) > 120:
                raise ValueError("Realtime clock is not close to current time")
            payload = generate_payload(scenario, source_id, stamp, index, count)
            result = post_reading(client, url, payload, key, connect_retries=connect_retries, sleep=sleep)
            expected = "invalid" if any(
                m["parameterCode"] == "DO" and m["value"] < 0
                for m in payload["measurements"]
            ) else "valid"
            if result["validationStatus"] != expected:
                raise IngestError(f"Unexpected validationStatus={result['validationStatus']}; expected {expected}")
            ids.append(result["readingId"])
            print(f"SIMULATION {index + 1}/{count}: readingId={result['readingId']} validationStatus={expected}")
    return ids


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Nitrá scenario simulator; preview by default, explicit --send")
    parser.add_argument("--scenario", choices=SCENARIOS, default="oxygen_decline")
    parser.add_argument("--source-id", default="SIM-001")
    parser.add_argument("--count", type=int, default=None)
    parser.add_argument("--cadence-minutes", type=int, choices=(5, 60), default=5,
                        help="Preview-only sample cadence")
    parser.add_argument("--as-of", help="Preview-only timeline end, timezone-aware ISO 8601")
    parser.add_argument("--output", type=Path, help="Preview-only JSON report output")
    parser.add_argument("--send", action="store_true", help="Explicit realtime HTTP POST; NEVER backfill")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--pond-id", default="P001")
    parser.add_argument("--interval-seconds", type=float, default=300.0)
    parser.add_argument("--timeout-seconds", type=float, default=5.0)
    parser.add_argument("--connect-retries", type=int, default=2)
    args = parser.parse_args(argv)
    try:
        if args.send:
            if args.output or args.as_of:
                raise ValueError("--as-of/--output are preview-only; realtime --send cannot backfill")
            send_realtime(
                scenario=args.scenario, source_id=args.source_id,
                base_url=args.base_url, pond_id=args.pond_id,
                count=3 if args.count is None else args.count,
                interval_seconds=args.interval_seconds,
                timeout_seconds=args.timeout_seconds,
                connect_retries=args.connect_retries,
            )
        else:
            as_of = datetime.fromisoformat(args.as_of.replace("Z", "+00:00")) if args.as_of else None
            report = generate_preview(
                scenario=args.scenario, source_id=args.source_id,
                count=37 if args.count is None else args.count,
                cadence_minutes=args.cadence_minutes, as_of=as_of,
            )
            document = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(document, encoding="utf-8")
                print(f"SYNTHETIC PREVIEW ONLY: {args.output} ({report['measurementCount']} samples); no POST")
            else:
                print(document, end="")
        return 0
    except (ValueError, IngestError) as exc:
        print(f"SCENARIO ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
