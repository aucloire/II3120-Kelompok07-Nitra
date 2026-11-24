"""Contract tests for development-only simulated telemetry."""

import contextlib
import io
import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import httpx

from iot.simulator import send_readings as simulator


NOW = datetime(2026, 11, 25, 1, 0, tzinfo=timezone(timedelta(hours=7)))
KEY = "example-development-secret-long"


def accepted(status="valid"):
    return {"readingId": "READ-123", "receivedAt": "2026-11-24T18:00:02Z", "validationStatus": status}


class PayloadTests(unittest.TestCase):
    def test_normal_contract(self):
        p = simulator.build_payload("normal", "SIM-001", NOW)
        self.assertEqual(p["sourceType"], "simulation")
        self.assertEqual(p["sourceIdentifier"], "SIM-001")
        self.assertNotIn("deviceId", p)
        self.assertEqual(p["recordedAt"], "2026-11-25T01:00:00+07:00")
        self.assertEqual([m["parameterCode"] for m in p["measurements"]], ["DO", "PH", "TEMPERATURE", "SALINITY"])
        self.assertEqual([m["unit"] for m in p["measurements"]], ["mg/L", None, "°C", "ppt"])

    def test_partial_contains_only_two_parameters(self):
        p = simulator.build_payload("partial", "SIM-001", NOW)
        self.assertEqual(len(p["measurements"]), 2)

    def test_invalid_mode_is_schema_valid_but_range_invalid(self):
        p = simulator.build_payload("invalid", "SIM-001", NOW)
        self.assertEqual(p["measurements"][0]["value"], -1)
        self.assertEqual(p["measurements"][0]["unit"], "mg/L")

    def test_low_do_is_not_claimed_as_actual_alert(self):
        p = simulator.build_payload("low_do", "SIM-001", NOW)
        self.assertLess(p["measurements"][0]["value"], 4.0)

    def test_successive_payloads_have_small_variation(self):
        a = simulator.build_payload("normal", "SIM-001", NOW, sequence=0)
        b = simulator.build_payload("normal", "SIM-001", NOW, sequence=1)
        self.assertNotEqual(a["measurements"][0]["value"], b["measurements"][0]["value"])

    def test_reject_naive_timestamp(self):
        with self.assertRaises(ValueError):
            simulator.build_payload("normal", "SIM-001", NOW.replace(tzinfo=None))

    def test_reject_invalid_source_id(self):
        for value in ("", "..", "space id", "a/../../bad", "a" * 81):
            with self.subTest(value=value), self.assertRaises(ValueError):
                simulator.build_payload("normal", value, NOW)

    def test_endpoint_validation(self):
        self.assertEqual(simulator.endpoint("http://localhost:8002", "P001"), "http://localhost:8002/api/v1/ponds/P001/readings")
        with self.assertRaises(ValueError):
            simulator.endpoint("http://example.org", "P001")
        with self.assertRaises(ValueError):
            simulator.endpoint("https://example.org", "P001")
        with self.assertRaises(ValueError):
            simulator.endpoint("https://user:pass@example.org", "P001")
        with self.assertRaises(ValueError):
            simulator.endpoint("http://localhost:8002/api/v1", "P001")
        with self.assertRaises(ValueError):
            simulator.endpoint("http://localhost:8002", "../")


class PostingTests(unittest.TestCase):
    def make_client(self, handler):
        return httpx.Client(transport=httpx.MockTransport(handler))

    def test_201_valid_with_correct_header(self):
        seen = {}

        def handler(request):
            seen["header"] = request.headers["X-Device-Key"]
            seen["payload"] = json.loads(request.content)
            return httpx.Response(201, json=accepted())

        with self.make_client(handler) as client:
            result = simulator.post_reading(client, "http://localhost/api/v1/ponds/P001/readings", simulator.build_payload("normal", "SIM-001", NOW), KEY)
        self.assertEqual(result["validationStatus"], "valid")
        self.assertEqual(seen["header"], KEY)
        self.assertEqual(seen["payload"]["sourceType"], "simulation")

    def test_201_invalid_not_interpreted_as_valid(self):
        with self.make_client(lambda request: httpx.Response(201, json=accepted("invalid"))) as client:
            self.assertEqual(simulator.post_reading(client, "http://localhost/path", {}, KEY)["validationStatus"], "invalid")

    def test_http_401_does_not_retry_and_does_not_echo_secret(self):
        calls = []
        def handler(request):
            calls.append(1)
            return httpx.Response(401, json={"detail": KEY})
        with self.make_client(handler) as client:
            with self.assertRaises(simulator.IngestError) as cm:
                simulator.post_reading(client, "http://localhost/path", {}, KEY, sleep=lambda s: self.fail("must not sleep"))
        self.assertEqual(len(calls), 1)
        self.assertNotIn(KEY, str(cm.exception))

    def test_http_503_does_not_retry(self):
        calls = []
        def handler(request):
            calls.append(1)
            return httpx.Response(503)
        with self.make_client(handler) as client:
            with self.assertRaises(simulator.IngestError):
                simulator.post_reading(client, "http://localhost/path", {}, KEY)
        self.assertEqual(len(calls), 1)

    def test_connect_error_retries_then_succeeds(self):
        calls, sleeps = [], []
        def handler(request):
            calls.append(1)
            if len(calls) <= 2:
                raise httpx.ConnectError("refused")
            return httpx.Response(201, json=accepted())
        with self.make_client(handler) as client:
            result = simulator.post_reading(client, "http://localhost/path", {}, KEY, connect_retries=2, sleep=sleeps.append)
        self.assertEqual(result["validationStatus"], "valid")
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleeps, [0.25, 0.5])

    def test_read_timeout_must_not_retry(self):
        calls = []
        def handler(request):
            calls.append(1)
            raise httpx.ReadTimeout("after request may have been stored")
        with self.make_client(handler) as client:
            with self.assertRaisesRegex(simulator.IngestError, "Delivery uncertain"):
                simulator.post_reading(client, "http://localhost/path", {}, KEY)
        self.assertEqual(len(calls), 1)

    def test_malformed_201_not_accepted(self):
        for body in ({"readingId": "id", "receivedAt": "2026-11-24T18:00:02", "validationStatus": "valid"}, {"receivedAt": "2026-11-24T18:00:02Z", "validationStatus": "valid"}, {"readingId": "id", "receivedAt": "2026-11-24T18:00:02Z", "validationStatus": "okay"}):
            with self.subTest(body=body), self.make_client(lambda req: httpx.Response(201, json=body)) as client:
                with self.assertRaises(simulator.IngestError):
                    simulator.post_reading(client, "http://localhost/path", {}, KEY)

    def test_missing_or_short_key_is_rejected(self):
        with self.make_client(lambda r: self.fail("Must not send")) as client:
            with self.assertRaises(simulator.IngestError):
                simulator.post_reading(client, "http://localhost/path", {}, "short")


class ExecutionTests(unittest.TestCase):
    def test_dry_run_needs_no_key_and_sends_nothing(self):
        with patch.dict(os.environ, {simulator.KEY_VARIABLE: ""}), contextlib.redirect_stdout(io.StringIO()) as output:
            code = simulator.execute(base_url="http://localhost:8002", pond_id="P001", source_id="SIM-001", mode="normal", count=1, interval_seconds=60, timeout_seconds=5, connect_retries=0, dry_run=True, now=lambda: NOW, client_factory=lambda **kw: self.fail("No client needed"))
        self.assertEqual(code, 0)
        self.assertIn('"sourceType": "simulation"', output.getvalue())
        self.assertIn("no HTTP request", output.getvalue())

    def test_execute_rejects_unexpected_invalid_status(self):
        def factory(**kwargs):
            return httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(201, json=accepted("invalid"))))
        with patch.dict(os.environ, {simulator.KEY_VARIABLE: KEY}), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(simulator.IngestError, "Unexpected validationStatus"):
                simulator.execute(base_url="http://localhost:8002", pond_id="P001", source_id="SIM-001", mode="normal", count=1, interval_seconds=60, timeout_seconds=5, connect_retries=0, dry_run=False, now=lambda: NOW, client_factory=factory)

    def test_invalid_mode_accepts_invalid_status(self):
        def factory(**kwargs):
            return httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(201, json=accepted("invalid"))))
        with patch.dict(os.environ, {simulator.KEY_VARIABLE: KEY}), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(simulator.execute(base_url="http://localhost:8002", pond_id="P001", source_id="SIM-001", mode="invalid", count=1, interval_seconds=60, timeout_seconds=5, connect_retries=0, dry_run=False, now=lambda: NOW, client_factory=factory), 0)

    def test_cli_rejects_invalid_count(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(simulator.main(["--count", "0", "--dry-run"]), 1)

    def test_cli_dry_run_output_has_no_secrets(self):
        with patch.dict(os.environ, {simulator.KEY_VARIABLE: KEY}), contextlib.redirect_stdout(io.StringIO()) as out:
            code = simulator.main(["--dry-run"])
        self.assertEqual(code, 0)
        self.assertNotIn(KEY, out.getvalue())

    def test_multi_batch_sends_new_timestamps(self):
        sent = []
        clock = iter([NOW, NOW + timedelta(seconds=1)])
        def factory(**kwargs):
            def handler(request):
                sent.append(json.loads(request.content))
                return httpx.Response(201, json=accepted())
            return httpx.Client(transport=httpx.MockTransport(handler))
        with patch.dict(os.environ, {simulator.KEY_VARIABLE: KEY}), contextlib.redirect_stdout(io.StringIO()):
            code = simulator.execute(base_url="http://localhost:8002", pond_id="P001", source_id="SIM-001", mode="normal", count=2, interval_seconds=1, timeout_seconds=5, connect_retries=0, dry_run=False, now=lambda: next(clock), sleep=lambda _: None, client_factory=factory)
        self.assertEqual(code, 0)
        self.assertEqual(len(sent), 2)
        self.assertNotEqual(sent[0]["recordedAt"], sent[1]["recordedAt"])


if __name__ == "__main__":
    unittest.main()
