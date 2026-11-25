"""Offline contract tests for Wokwi → localhost relay; never contact Nitrá server."""

import json
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from http.server import HTTPServer
from pathlib import Path

import httpx

from iot.esp32.wokwi.bridge import (
    BridgeError, Relay, SOURCE_ID, build_ingestion_payload, decode_frame,
    latest_capture_frame, make_handler,
)

KEY = "local-dev-key-long-enough"
NOW = datetime(2026, 11, 25, 2, 0, tzinfo=timezone.utc)


def frame(*, uptime=7000, mode="manual_sliders"):
    return {
        "kind": "nitra_wokwi_preview_v1", "sourceType": "simulation",
        "sourceIdentifier": SOURCE_ID, "uptimeMs": uptime, "demoMode": mode,
        "measurements": [
            {"parameterCode": "DO", "value": 5.4, "unit": "mg/L"},
            {"parameterCode": "PH", "value": 7.2, "unit": None},
            {"parameterCode": "SALINITY", "value": 22.0, "unit": "ppt"},
            {"parameterCode": "TEMPERATURE", "value": 28.5, "unit": "°C"},
        ],
    }


def wire(obj):
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


class DecodeTests(unittest.TestCase):
    def test_valid_wokwi_frame_is_accepted(self):
        self.assertEqual(decode_frame(wire(frame()))["sourceIdentifier"], SOURCE_ID)

    def test_host_clock_is_used_and_not_device_uptime(self):
        sample = build_ingestion_payload(decode_frame(wire(frame(uptime=123))), now=NOW)
        self.assertEqual(sample["sourceType"], "simulation")
        self.assertEqual(sample["sourceIdentifier"], SOURCE_ID)
        self.assertEqual(sample["recordedAt"], "2026-11-25T02:00:00+00:00")
        self.assertNotIn("uptimeMs", sample)
        self.assertNotIn("deviceId", sample)

    def test_source_cannot_be_spoofed_as_iot_or_another_wokwi(self):
        for k, value in (("sourceType", "iot"), ("sourceIdentifier", "OTHER"),
                         ("kind", "other"), ("demoMode", "real_sensor")):
            with self.subTest(k=k):
                sample = frame()
                sample[k] = value
                with self.assertRaises(BridgeError):
                    decode_frame(wire(sample))

    def test_extra_fields_are_rejected(self):
        sample = frame()
        sample["recordedAt"] = "2099-01-01T00:00:00Z"
        with self.assertRaises(BridgeError):
            decode_frame(wire(sample))

    def test_duplicate_json_field_rejected(self):
        raw = wire(frame()).replace(b'"uptimeMs": 7000', b'"uptimeMs": 4, "uptimeMs": 7000')
        with self.assertRaisesRegex(BridgeError, "Duplicate"):
            decode_frame(raw)

    def test_nonfinite_boolean_and_bad_range_rejected(self):
        for invalid in (float("nan"), float("inf"), -1, True, "5.4"):
            with self.subTest(value=invalid):
                sample = frame()
                sample["measurements"][0]["value"] = invalid
                with self.assertRaises(BridgeError):
                    decode_frame(wire(sample))

    def test_bad_units_and_duplicate_parameter_rejected(self):
        sample = frame()
        sample["measurements"][1]["unit"] = "pH"
        with self.assertRaises(BridgeError):
            decode_frame(wire(sample))
        sample = frame()
        sample["measurements"][1]["parameterCode"] = "DO"
        with self.assertRaises(BridgeError):
            decode_frame(wire(sample))

    def test_optional_temperature_absent_is_not_fabricated(self):
        sample = frame()
        sample["measurements"].pop()
        result = decode_frame(wire(sample))
        self.assertEqual(len(result["measurements"]), 3)

    def test_reject_large_or_malformed_frames(self):
        for item in (b"{}", b"bad-json", b" " * 5000, b""):
            with self.subTest(n=len(item)), self.assertRaises(BridgeError):
                decode_frame(item)

    def test_capture_picks_last_complete_line_without_http(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "capture.txt"
            path.write_text('NITRA VIRTUAL DEVICE\n' + wire(frame(uptime=123)).decode() +
                            '\nDEMO: synthetic oxygen decline started\n' +
                            wire(frame(uptime=456, mode="oxygen_decline")).decode() + '\n',
                            encoding="utf-8")
            self.assertEqual(latest_capture_frame(path)["uptimeMs"], 456)

    def test_windows_utf8_bom_capture_is_accepted(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "capture.txt"
            path.write_bytes(b"\xef\xbb\xbf" + wire(frame()))
            self.assertEqual(latest_capture_frame(path)["uptimeMs"], 7000)

    def test_missing_capture_and_oversize_capture_refused(self):
        with self.assertRaises(BridgeError):
            latest_capture_frame(Path("/nonexistent/nitra-serial"))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "huge.txt"
            path.write_bytes(b"x" * 1_048_577)
            with self.assertRaises(BridgeError):
                latest_capture_frame(path)

    def test_unhashable_fields_fail_cleanly(self):
        sample = frame()
        sample["demoMode"] = ["manual_sliders"]
        with self.assertRaises(BridgeError):
            decode_frame(wire(sample))
        sample = frame()
        sample["measurements"][0]["parameterCode"] = ["DO"]
        with self.assertRaises(BridgeError):
            decode_frame(wire(sample))


class RelayTests(unittest.TestCase):
    def test_preview_does_not_open_backend_or_need_a_key(self):
        relay = Relay(base_url="http://localhost:8002", pond_id="P001", send=False,
                      now=lambda: NOW, clock=lambda: 100,
                      client_factory=lambda **kw: self.fail("preview must not create HTTP client"))
        result = relay.process(wire(frame()))
        self.assertFalse(result["forwarded"])
        self.assertEqual(result["bridgeMode"], "preview")

    def test_explicit_forward_posts_only_simulation_to_local_backend(self):
        calls = []
        def factory(**kwargs):
            self.assertFalse(kwargs["trust_env"])
            def handler(request):
                calls.append((request, json.loads(request.content)))
                return httpx.Response(201, json={
                    "readingId": "RD-1", "validationStatus": "valid", "receivedAt": "2026-11-25T02:00:01Z"
                })
            return httpx.Client(transport=httpx.MockTransport(handler), **kwargs)
        relay = Relay(base_url="http://localhost:8002", pond_id="P001", send=True,
                      key=KEY, now=lambda: NOW, clock=lambda: 100, client_factory=factory)
        result = relay.process(wire(frame()))
        self.assertTrue(result["forwarded"])
        self.assertEqual(result["readingId"], "RD-1")
        self.assertEqual(len(calls), 1)
        request, body = calls[0]
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.headers["X-Device-Key"], KEY)
        self.assertEqual(request.url.path, "/api/v1/ponds/P001/readings")
        self.assertEqual(body["sourceType"], "simulation")
        self.assertEqual(body["recordedAt"], "2026-11-25T02:00:00+00:00")
        self.assertNotIn(KEY, json.dumps(result))

    def test_relay_refuses_nonlocal_backend(self):
        with self.assertRaises(ValueError):
            Relay(base_url="https://remote.example", pond_id="P001", send=False)

    def test_explicit_send_requires_key(self):
        with self.assertRaisesRegex(BridgeError, "NITRA_SIMULATION_API_KEY"):
            Relay(base_url="http://localhost:8002", pond_id="P001", send=True, key="")

    def test_duplicate_and_rapid_frames_blocked(self):
        relay = Relay(base_url="http://localhost:8002", pond_id="P001", send=False,
                      now=lambda: NOW, clock=lambda: 100)
        relay.process(wire(frame()))
        with self.assertRaisesRegex(BridgeError, "Duplicate"):
            relay.process(wire(frame()))
        with self.assertRaisesRegex(BridgeError, "quickly"):
            relay.process(wire(frame(uptime=9000)))

    def test_no_retry_after_read_timeout(self):
        calls = []
        def factory(**kwargs):
            def handler(request):
                calls.append(1)
                raise httpx.ReadTimeout("uncertain delivery")
            return httpx.Client(transport=httpx.MockTransport(handler), **kwargs)
        relay = Relay(base_url="http://localhost:8002", pond_id="P001", send=True,
                      key=KEY, now=lambda: NOW, clock=lambda: 100, client_factory=factory)
        with self.assertRaisesRegex(BridgeError, "delivery uncertain"):
            relay.process(wire(frame()))
        with self.assertRaises(BridgeError):
            relay.process(wire(frame()))
        self.assertEqual(len(calls), 1)

    def test_relay_refuses_other_http_paths_and_wrong_content_type(self):
        relay = Relay(base_url="http://localhost:8002", pond_id="P001", send=False,
                      now=lambda: NOW, clock=lambda: 100)
        srv = HTTPServer(("127.0.0.1", 0), make_handler(relay))
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            with httpx.Client(trust_env=False) as client:
                origin = f"http://127.0.0.1:{srv.server_port}"
                self.assertEqual(client.get(origin + "/health").status_code, 200)
                self.assertEqual(client.post(origin + "/other", content=wire(frame()),
                                             headers={"Content-Type": "application/json"}).status_code, 404)
                self.assertEqual(client.post(origin + "/telemetry", content=wire(frame()),
                                             headers={"Content-Type": "text/plain"}).status_code, 415)
                r = client.post(origin + "/telemetry", json=frame())
                self.assertEqual(r.status_code, 200)
                self.assertFalse(r.json()["forwarded"])
                self.assertEqual(client.post(origin + "/telemetry", json=frame()).status_code, 400)
        finally:
            srv.shutdown()
            srv.server_close()
            thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
