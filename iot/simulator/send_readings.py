"""Send explicitly simulated water-quality readings to Nitrá's monitoring API.

This is a development-only data source, not a physical sensor or AI predictor.
"""

import argparse
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timezone
from typing import Callable
from urllib.parse import quote, urlsplit

import httpx

MODES = ("normal", "low_do", "partial", "invalid")
DEFAULT_BASE_URL = "http://localhost:8002"
KEY_VARIABLE = "NITRA_SIMULATION_API_KEY"
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\Z")


class IngestError(Exception):
    """A sanitized error from the simulated ingestion attempt."""


def validate_base_url(value: str) -> str:
    """Require a local development API origin; never send keys to remote hosts."""
    parsed = urlsplit(value)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Base URL must be an HTTP(S) origin without path, credentials or query")
    if parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("The development simulator only targets localhost")
    return value.rstrip("/")


def validate_identifier(value: str, maximum: int, label: str) -> str:
    if not 1 <= len(value) <= maximum or IDENTIFIER.fullmatch(value) is None:
        raise ValueError(f"{label} must be 1–{maximum} letters/digits/._- (starting alphanumeric)")
    return value


def build_payload(mode: str, source_id: str, observed_at: datetime, sequence: int = 0) -> dict:
    """Build one backend-compatible synthetic batch; never label it as physical IoT."""
    if mode not in MODES:
        raise ValueError(f"Unknown mode: {mode}")
    validate_identifier(source_id, 80, "Source ID")
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("Timestamp must be timezone-aware")
    if sequence < 0:
        raise ValueError("Sequence must be nonnegative")

    # Small deterministic variation prevents simulating an accidental flatline.
    do = round(5.40 + (sequence % 7 - 3) * 0.03, 3)
    ph = round(7.60 + (sequence % 5 - 2) * 0.01, 3)
    temperature = round(29.10 + (sequence % 7 - 3) * 0.04, 3)
    salinity = round(20.00 + (sequence % 5 - 2) * 0.05, 3)
    if mode == "low_do":
        do = round(2.00 + (sequence % 7 - 3) * 0.03, 3)
    if mode == "invalid":
        do = -1.0  # Valid JSON/schema, rejected by backend engineering range.
    measurements = [
        {"parameterCode": "DO", "value": do, "unit": "mg/L"},
        {"parameterCode": "PH", "value": ph, "unit": None},
    ]
    if mode != "partial":
        measurements.extend(
            [
                {"parameterCode": "TEMPERATURE", "value": temperature, "unit": "°C"},
                {"parameterCode": "SALINITY", "value": salinity, "unit": "ppt"},
            ]
        )
    return {
        "sourceType": "simulation",
        "sourceIdentifier": source_id,
        "recordedAt": observed_at.isoformat(timespec="seconds"),
        "measurements": measurements,
    }


def endpoint(base_url: str, pond_id: str) -> str:
    validate_identifier(pond_id, 32, "Pond ID")
    return f"{validate_base_url(base_url)}/api/v1/ponds/{quote(pond_id, safe='')}/readings"


def post_reading(
    client: httpx.Client,
    url: str,
    payload: dict,
    device_key: str,
    *,
    connect_retries: int = 2,
    sleep: Callable[[float], None] = time.sleep,
) -> dict:
    """Retry only pre-delivery connection failures; never blindly replay a POST."""
    if not 0 <= connect_retries <= 5:
        raise ValueError("connect_retries must be 0–5")
    if not device_key or len(device_key) < 16:
        raise IngestError(f"{KEY_VARIABLE} is missing or shorter than 16 characters")
    # No log or exception includes secret material or the request headers.
    for attempt in range(connect_retries + 1):
        try:
            response = client.post(
                url,
                json=payload,
                headers={"X-Device-Key": device_key, "Content-Type": "application/json"},
            )
            break
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            if attempt == connect_retries:
                raise IngestError("Connection failed before sending (retry limit reached)") from exc
            sleep(min(0.25 * 2**attempt, 2.0))
        except httpx.RequestError as exc:
            raise IngestError(
                "Delivery uncertain after request start; no automatic retry to prevent duplicate readings"
            ) from exc
    if response.status_code != 201:
        raise IngestError(f"Reading rejected: HTTP {response.status_code} (no automatic POST retry)")
    try:
        result = response.json()
    except ValueError as exc:
        raise IngestError("HTTP 201 returned non-JSON response") from exc
    if not isinstance(result, dict):
        raise IngestError("HTTP 201 returned an invalid response object")
    if not isinstance(result.get("readingId"), str) or not result["readingId"].strip():
        raise IngestError("HTTP 201 response missing readingId")
    if result.get("validationStatus") not in ("valid", "invalid", "pending"):
        raise IngestError("HTTP 201 response missing recognized validationStatus")
    try:
        received = datetime.fromisoformat(result["receivedAt"].replace("Z", "+00:00"))
        if received.tzinfo is None or received.utcoffset() is None:
            raise ValueError("missing offset")
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise IngestError("HTTP 201 response missing timezone-aware receivedAt") from exc
    return result


def execute(
    *,
    base_url: str,
    pond_id: str,
    source_id: str,
    mode: str,
    count: int,
    interval_seconds: float,
    timeout_seconds: float,
    connect_retries: int,
    dry_run: bool,
    now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    sleep: Callable[[float], None] = time.sleep,
    client_factory: Callable[..., httpx.Client] = httpx.Client,
) -> int:
    url = endpoint(base_url, pond_id)
    validate_identifier(source_id, 80, "Source ID")
    if mode not in MODES or not 1 <= count <= 10000:
        raise ValueError("Invalid mode or count (1–10000)")
    if not math.isfinite(interval_seconds) or not 1 <= interval_seconds <= 3600:
        raise ValueError("interval_seconds must be between 1 and 3600")
    if not math.isfinite(timeout_seconds) or not 0.5 <= timeout_seconds <= 30:
        raise ValueError("timeout_seconds must be between 0.5 and 30")
    if not 0 <= connect_retries <= 5:
        raise ValueError("connect_retries must be 0–5")
    if dry_run:
        payload = build_payload(mode, source_id, now(), 0)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        print("DRY RUN: no HTTP request was sent")
        return 0

    key = os.getenv(KEY_VARIABLE, "")
    if len(key) < 16:
        raise IngestError(f"Set {KEY_VARIABLE} to the matching backend source key (>=16 chars)")
    # Do not inherit proxy credentials/settings from the host for local simulation.
    with client_factory(timeout=timeout_seconds, trust_env=False) as client:
        for sequence in range(count):
            if sequence:
                sleep(interval_seconds)
            payload = build_payload(mode, source_id, now(), sequence)
            result = post_reading(
                client, url, payload, key, connect_retries=connect_retries, sleep=sleep
            )
            status = result["validationStatus"]
            print(f"SIMULATION {sequence + 1}/{count}: readingId={result['readingId']} validationStatus={status}")
            expected = "invalid" if mode == "invalid" else "valid"
            if status != expected:
                raise IngestError(f"Unexpected validationStatus={status}; expected {expected}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Nitrá development-only HTTP telemetry simulator")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--pond-id", default="P001")
    parser.add_argument("--source-id", default="SIM-001")
    parser.add_argument("--mode", choices=MODES, default="normal")
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--interval-seconds", type=float, default=60.0)
    parser.add_argument("--timeout-seconds", type=float, default=5.0)
    parser.add_argument("--connect-retries", type=int, default=2)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        return execute(**vars(args))
    except (ValueError, IngestError) as exc:
        print(f"SIMULATION ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
