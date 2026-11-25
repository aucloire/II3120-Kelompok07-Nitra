"""Local-only Wokwi virtual-device relay to Nitrá's development ingestion API.

The ESP32 never receives a backend API key. The relay accepts only Wokwi
simulation-preview envelopes and timestamps accepted samples on the host.
HTTP serving is preview-only unless --send was explicitly selected. Never
use this relay on a public address, in production, or with a real device.
"""

import argparse
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Callable

import httpx

from iot.simulator.send_readings import (
    IngestError, KEY_VARIABLE, endpoint, post_reading,
)

FRAME_KIND = "nitra_wokwi_preview_v1"
SOURCE_ID = "WOKWI-001"
MAX_BODY_BYTES = 4096
MAX_CAPTURE_BYTES = 1048576
MIN_FORWARD_INTERVAL_SECONDS = 5
ALLOWED_MODES = {"manual_sliders", "oxygen_decline"}
MEASUREMENT_UNITS = {"DO": "mg/L", "PH": None, "TEMPERATURE": "°C", "SALINITY": "ppt"}
ENGINEERING_RANGES = {
    "DO": (0.0, 40.0), "PH": (0.0, 14.0),
    "TEMPERATURE": (-5.0, 60.0), "SALINITY": (0.0, 70.0),
}


class BridgeError(ValueError):
    """Sanitized error, never includes original untrusted text or credentials."""


def _no_duplicate_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise BridgeError("Duplicate JSON property")
        result[key] = value
    return result


def decode_frame(raw: bytes) -> dict:
    """Validate the fixed serial envelope before any network operation."""
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_BODY_BYTES:
        raise BridgeError("Invalid preview frame size")
    try:
        frame = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_no_duplicate_pairs)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BridgeError("Invalid Wokwi preview JSON") from exc
    if not isinstance(frame, dict) or set(frame) != {
        "kind", "sourceType", "sourceIdentifier", "uptimeMs", "demoMode", "measurements"
    }:
        raise BridgeError("Unexpected Wokwi preview structure")
    if (frame["kind"] != FRAME_KIND or frame["sourceType"] != "simulation"
            or frame["sourceIdentifier"] != SOURCE_ID or not isinstance(frame["demoMode"], str)
            or frame["demoMode"] not in ALLOWED_MODES):
        raise BridgeError("Preview source or mode is invalid")
    if (type(frame["uptimeMs"]) is not int or not 0 <= frame["uptimeMs"] < 2**32):
        raise BridgeError("Invalid Wokwi uptime")
    rows = frame["measurements"]
    if not isinstance(rows, list) or not 3 <= len(rows) <= 4:
        raise BridgeError("Unexpected number of preview measurements")
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"parameterCode", "value", "unit"}:
            raise BridgeError("Malformed preview measurement")
        parameter = row["parameterCode"]
        if not isinstance(parameter, str) or parameter not in MEASUREMENT_UNITS or parameter in seen:
            raise BridgeError("Unknown or duplicate parameter")
        seen.add(parameter)
        if row["unit"] != MEASUREMENT_UNITS[parameter]:
            raise BridgeError("Unexpected parameter unit")
        value = row["value"]
        if type(value) not in (int, float) or not math.isfinite(value):
            raise BridgeError("Preview values must be finite numbers")
        low, high = ENGINEERING_RANGES[parameter]
        if not low <= value <= high:
            raise BridgeError("Preview value exceeds engineering screening range")
    if not {"DO", "PH", "SALINITY"}.issubset(seen):
        raise BridgeError("Expected DO, pH, and salinity from Wokwi")
    return frame


def build_ingestion_payload(frame: dict, *, now: datetime) -> dict:
    """Host clock supplies UTC timestamp, Wokwi uptime is never wall time."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Host clock must be timezone-aware")
    return {
        "sourceType": "simulation",
        "sourceIdentifier": SOURCE_ID,
        "recordedAt": now.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "measurements": frame["measurements"],
    }


def latest_capture_frame(path: Path) -> dict:
    try:
        if path.stat().st_size > MAX_CAPTURE_BYTES:
            raise BridgeError("Serial capture too large")
        data = path.read_bytes()
    except OSError as exc:
        raise BridgeError("Cannot read serial capture file") from exc
    if len(data) > MAX_CAPTURE_BYTES:
        raise BridgeError("Serial capture too large")
    # Wokwi also prints human-readable status lines. Use the final preview JSON
    # line, not the entire console transcript and not all historical frames.
    lines = [line.strip() for line in data.splitlines() if b'"nitra_wokwi_preview_v1"' in line]
    if not lines:
        raise BridgeError("No Nitrá Wokwi preview frame found in serial capture")
    return decode_frame(lines[-1])


class Relay:
    """Single-threaded host relay; one sample per unique Wokwi uptime."""

    def __init__(self, *, base_url: str, pond_id: str, send: bool,
                 key: str = "", now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 clock: Callable[[], float] = time.monotonic,
                 client_factory: Callable[..., httpx.Client] = httpx.Client):
        self.url = endpoint(base_url, pond_id)  # Only accepts localhost origins.
        if send and len(key) < 16:
            raise BridgeError(f"Set {KEY_VARIABLE} (>=16 characters) before enabling forwarding")
        self.send = send
        self.key = key
        self.now = now
        self.clock = clock
        self.client_factory = client_factory
        self.last_uptime: int | None = None
        self.last_forwarded_time: float | None = None

    def process(self, raw: bytes) -> dict:
        frame = decode_frame(raw)
        uptime = frame["uptimeMs"]
        if self.last_uptime is not None and uptime <= self.last_uptime:
            raise BridgeError("Duplicate or reset Wokwi uptime (restart bridge after ESP32 reset)")
        current = self.clock()
        if (self.last_forwarded_time is not None and
                current - self.last_forwarded_time < MIN_FORWARD_INTERVAL_SECONDS):
            raise BridgeError("Wokwi frames arrived too quickly")
        # Reserve the frame BEFORE POST. A timeout may mean it was persisted.
        self.last_uptime = uptime
        self.last_forwarded_time = current
        payload = build_ingestion_payload(frame, now=self.now())
        if not self.send:
            return {"bridgeMode": "preview", "sourceType": "simulation", "sourceIdentifier": SOURCE_ID,
                    "measurementCount": len(payload["measurements"]), "forwarded": False}
        try:
            with self.client_factory(timeout=5.0, trust_env=False) as client:
                result = post_reading(client, self.url, payload, self.key, connect_retries=0)
        except (IngestError, httpx.RequestError) as exc:
            raise BridgeError("Backend ingestion failed or delivery uncertain; frame will not be retried") from exc
        return {"bridgeMode": "forward", "sourceType": "simulation", "sourceIdentifier": SOURCE_ID,
                "measurementCount": len(payload["measurements"]), "forwarded": True,
                "readingId": result["readingId"], "validationStatus": result["validationStatus"]}


def make_handler(relay: Relay):
    class WokwiHandler(BaseHTTPRequestHandler):
        def _respond(self, status: int, body: dict):
            wire = (json.dumps(body, separators=(",", ":")) + "\n").encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(wire)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(wire)

        def do_GET(self):
            if self.path == "/health":
                self._respond(200, {"ok": True, "mode": "forward" if relay.send else "preview"})
            else:
                self._respond(404, {"error": "not_found"})

        def do_POST(self):
            if self.path != "/telemetry":
                self._respond(404, {"error": "not_found"})
                return
            if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
                self._respond(415, {"error": "application_json_required"})
                return
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                length = -1
            if length < 1 or length > MAX_BODY_BYTES:
                self._respond(413, {"error": "invalid_payload_size"})
                return
            try:
                result = relay.process(self.rfile.read(length))
            except BridgeError as exc:
                # Deliberately never reflect the untrusted data or API key.
                self._respond(400, {"error": str(exc)})
                return
            self._respond(200, result)

        def log_message(self, format, *args):
            # No request bodies, credentials or URLs are written to log output.
            return

    return WokwiHandler


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local-only Wokwi → Nitrá simulation relay (never physical IoT)")
    parser.add_argument("--file", type=Path, help="Read final Wokwi Serial Monitor JSON frame instead of HTTP server")
    parser.add_argument("--send", action="store_true", help="Explicitly forward one frame to development backend")
    parser.add_argument("--base-url", default="http://localhost:8002")
    parser.add_argument("--pond-id", default="P001")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    try:
        if not 1024 <= args.port <= 65535:
            raise BridgeError("Relay port must be between 1024 and 65535")
        relay = Relay(base_url=args.base_url, pond_id=args.pond_id,
                      send=args.send, key=os.getenv(KEY_VARIABLE, ""))
        if args.file is not None:
            frame = latest_capture_frame(args.file)
            result = relay.process(json.dumps(frame).encode("utf-8"))
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        with HTTPServer(("127.0.0.1", args.port), make_handler(relay)) as server:
            server.timeout = 2.0
            print(f"Wokwi loopback relay: http://127.0.0.1:{args.port}/telemetry")
            print("MODE: " + ("explicit forwarding to local dev backend" if args.send else "PREVIEW ONLY (no backend POST)"))
            print("Private Wokwi IoT Gateway is required for direct browser-Wokwi access.")
            server.serve_forever(poll_interval=0.5)
    except (ValueError, OSError, KeyboardInterrupt) as exc:
        if isinstance(exc, KeyboardInterrupt):
            print("Relay stopped")
            return 0
        print(f"WOKWI RELAY ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
