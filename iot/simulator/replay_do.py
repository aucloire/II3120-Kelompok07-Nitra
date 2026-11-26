"""Replay the fixed synthetic DO scenario into the dedicated development pond."""

import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

import httpx

from iot.simulator.send_readings import DEFAULT_BASE_URL, IngestError, endpoint, post_reading

POND_ID = "P-HYBRID"
SOURCE_ID = "SIM-DO-001"
KEY_VARIABLE = "NITRA_DO_REPLAY_API_KEY"
DATASET = Path(__file__).resolve().parent / "datasets" / "synthetic_do.csv"


def load_dataset(path: Path = DATASET) -> list[float]:
    with path.open(encoding="utf-8", newline="") as handle:
        rows = csv.DictReader(handle)
        if rows.fieldnames != ["elapsed_seconds", "do_mg_l"]:
            raise ValueError("Unexpected synthetic dataset columns")
        values = []
        for i, row in enumerate(rows):
            try:
                elapsed = int(row["elapsed_seconds"])
                value = Decimal(row["do_mg_l"])
            except (InvalidOperation, TypeError, ValueError) as exc:
                raise ValueError("Invalid synthetic dataset row") from exc
            if (None in row or elapsed != i * 300 or not value.is_finite()
                    or not 0 <= value <= 40 or value != value.quantize(Decimal("0.001"))):
                raise ValueError("Unexpected cadence or DO value")
            values.append(float(value))
        if len(values) != 37:
            raise ValueError("Expected 37 observations spanning three hours")
        return values


def build_payload(value: float, recorded_at: datetime) -> dict:
    if recorded_at.tzinfo is None or recorded_at.utcoffset() is None:
        raise ValueError("Timestamp must be timezone-aware")
    if not 0 <= value <= 40:
        raise ValueError("DO is outside the engineering range")
    return {
        "sourceType": "simulation",
        "sourceIdentifier": SOURCE_ID,
        "recordedAt": recorded_at.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "measurements": [{"parameterCode": "DO", "value": value, "unit": "mg/L"}],
    }


def replay(*, base_url=DEFAULT_BASE_URL, interval_seconds=300, send=False,
           now=lambda: datetime.now(timezone.utc), sleep=time.sleep, client_factory=httpx.Client):
    if interval_seconds not in (5, 300):
        raise ValueError("Choose 300-second cadence or 5-second accelerated demonstration")
    url = endpoint(base_url, POND_ID)
    values = load_dataset()
    mode = "accelerated demonstration" if interval_seconds == 5 else "five-minute replay"
    print(f"SYNTHETIC DO | {POND_ID} | {SOURCE_ID} | {mode} | {len(values)} observations")
    if not send:
        print(json.dumps(build_payload(values[0], now()), indent=2))
        print("Preview only; no HTTP request sent")
        return 0
    key = os.getenv(KEY_VARIABLE, "")
    if len(key) < 16:
        raise IngestError(f"Set {KEY_VARIABLE} to the matching simulation source key")
    with client_factory(timeout=5.0, trust_env=False, follow_redirects=False) as client:
        for i, value in enumerate(values):
            if i:
                sleep(interval_seconds)
            response = post_reading(client, url, build_payload(value, now()), key,
                                    connect_retries=0, sleep=sleep)
            print(f"SYNTHETIC DO {i + 1}/{len(values)}: {value:.2f} mg/L | "
                  f"readingId={response['readingId']} | {response['validationStatus']}")
            if response["validationStatus"] != "valid":
                raise IngestError("Unexpected validation status; replay stopped")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--interval-seconds", type=int, choices=(5, 300), default=300)
    parser.add_argument("--send", action="store_true")
    try:
        return replay(**vars(parser.parse_args(argv)))
    except (ValueError, OSError, IngestError) as exc:
        print(f"DO REPLAY ERROR: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("DO replay stopped; stored readings retained")
        return 130


if __name__ == "__main__":
    sys.exit(main())
