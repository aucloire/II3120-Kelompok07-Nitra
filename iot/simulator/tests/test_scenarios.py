"""Offline contract tests for the scenario simulator (no backend writes)."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import httpx

from iot.simulator import scenarios

NOW = datetime.now(timezone.utc).replace(microsecond=0)
KEY = "temporary-synthetic-key-of-sufficient-length"


def value(payload, parameter):
    return next(m["value"] for m in payload["measurements"] if m["parameterCode"] == parameter)


class ScenarioGenerationTests(unittest.TestCase):
    def test_all_scenarios_are_explicitly_simulated_with_canonical_units(self):
        for name in scenarios.SCENARIOS:
            with self.subTest(name=name):
                item = scenarios.generate_payload(name, "SIM-001", NOW, 0, 37)
                self.assertEqual(item["sourceType"], "simulation")
                self.assertEqual(item["sourceIdentifier"], "SIM-001")
                self.assertNotIn("deviceId", item)
                self.assertTrue(item["recordedAt"].endswith("+00:00"))
                units = {m["parameterCode"]: m["unit"] for m in item["measurements"]}
                self.assertEqual(units, {"DO": "mg/L", "PH": None, "TEMPERATURE": "°C", "SALINITY": "ppt"})

    def test_decline_crosses_illustrative_low_range(self):
        first = scenarios.generate_payload("oxygen_decline", "SIM-001", NOW, 0, 37)
        last = scenarios.generate_payload("oxygen_decline", "SIM-001", NOW, 36, 37)
        self.assertGreater(value(first, "DO"), 6)
        self.assertLess(value(last, "DO"), 3)
        self.assertGreater(value(last, "TEMPERATURE"), value(first, "TEMPERATURE"))

    def test_recovery_is_rising_but_not_aeration_control(self):
        start = value(scenarios.generate_payload("oxygen_recovery", "SIM-001", NOW, 0, 37), "DO")
        end = value(scenarios.generate_payload("oxygen_recovery", "SIM-001", NOW, 36, 37), "DO")
        self.assertLess(start, 3)
        self.assertGreater(end, 6)

    def test_flatline_exact_constant(self):
        readings = [value(scenarios.generate_payload("sensor_flatline", "SIM-001", NOW, i, 37), "DO") for i in range(37)]
        self.assertEqual(set(readings), {5.08})

    def test_dropout_omits_only_do_without_zero_imputation(self):
        p = scenarios.generate_payload("sensor_dropout", "SIM-001", NOW, 4, 37)
        self.assertEqual([m["parameterCode"] for m in p["measurements"]], ["PH", "TEMPERATURE", "SALINITY"])
        self.assertNotIn("DO", [m["parameterCode"] for m in p["measurements"]])
        p0 = scenarios.generate_payload("sensor_dropout", "SIM-001", NOW, 0, 37)
        self.assertEqual(len(p0["measurements"]), 4)

    def test_out_of_range_is_isolated_to_one_sample(self):
        values = [value(scenarios.generate_payload("sensor_out_of_range", "SIM-001", NOW, i, 37), "DO") for i in range(37)]
        self.assertEqual(values.count(-1.0), 1)
        self.assertTrue(all(x >= 0 for x in values if x != -1.0))

    def test_input_rejection(self):
        with self.assertRaisesRegex(ValueError, "timezone"):
            scenarios.generate_payload("stable", "SIM-001", NOW.replace(tzinfo=None), 0, 37)
        with self.assertRaisesRegex(ValueError, "sequence"):
            scenarios.generate_payload("stable", "SIM-001", NOW, 37, 37)
        with self.assertRaises(ValueError):
            scenarios.generate_payload("stable", "../../bad", NOW, 0, 1)
        with self.assertRaises(ValueError):
            scenarios.generate_payload("unknown", "SIM-001", NOW, 0, 1)


class ScenarioPreviewTests(unittest.TestCase):
    def test_preview_exact_cadence_has_37_historical_rows(self):
        anchor = NOW - timedelta(minutes=10)
        report = scenarios.generate_preview(scenario="oxygen_decline", as_of=anchor)
        samples = report["samples"]
        self.assertEqual(len(samples), 37)
        self.assertTrue(report["synthetic"])
        self.assertTrue(report["replayOnly"])
        self.assertEqual(report["sourceType"], "simulation")
        times = [datetime.fromisoformat(p["recordedAt"]) for p in samples]
        self.assertEqual(times[-1], anchor)
        self.assertTrue(all(b - a == timedelta(minutes=5) for a, b in zip(times, times[1:])))
        self.assertNotIn("predictedValue", report)

    def test_hourly_preview_supported(self):
        report = scenarios.generate_preview(scenario="stable", cadence_minutes=60, count=6)
        self.assertEqual(len(report["samples"]), 6)
        self.assertEqual(report["cadenceMinutes"], 60)
        times = [datetime.fromisoformat(p["recordedAt"]) for p in report["samples"]]
        self.assertEqual(times[-1] - times[0], timedelta(hours=5))

    def test_future_and_naive_as_of_rejected(self):
        with self.assertRaises(ValueError):
            scenarios.generate_preview(scenario="stable", as_of=NOW + timedelta(days=1))
        with self.assertRaisesRegex(ValueError, "timezone"):
            scenarios.generate_preview(scenario="stable", as_of=NOW.replace(tzinfo=None))
        with self.assertRaises(ValueError):
            scenarios.generate_preview(scenario="stable", cadence_minutes=10)

    def test_default_preview_needs_no_key_or_http(self):
        with patch.dict(os.environ, {"NITRA_SIMULATION_API_KEY": ""}), contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(scenarios.main(["--scenario", "oxygen_decline", "--count", "3"]), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(len(result["samples"]), 3)

    def test_preview_can_write_json_report_without_http(self):
        with tempfile.TemporaryDirectory() as folder:
            report_file = Path(folder) / "demo" / "timeline.json"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(scenarios.main(["--scenario", "sensor_dropout", "--count", "9", "--output", str(report_file)]), 0)
            report = json.loads(report_file.read_text(encoding="utf-8"))
            self.assertEqual(len(report["samples"]), 9)
            self.assertEqual(report["scenario"], "sensor_dropout")
            self.assertTrue(report["replayOnly"])

    def test_preview_cannot_be_used_as_fast_forward_http_backfill(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(scenarios.main(["--send", "--as-of", NOW.isoformat()]), 1)
            self.assertEqual(scenarios.main(["--send", "--output", "something.json"]), 1)


class ScenarioSendingTests(unittest.TestCase):
    def test_http_send_uses_current_clock_no_fake_future_or_history(self):
        sent = []
        def handler(request):
            self.assertEqual(request.method, "POST")
            self.assertEqual(request.headers["X-Device-Key"], KEY)
            sent.append(json.loads(request.content))
            return httpx.Response(201, json={
                "readingId": "sim-" + str(len(sent)),
                "receivedAt": NOW.isoformat(),
                "validationStatus": "valid",
            })
        def factory(**kwargs):
            self.assertFalse(kwargs["trust_env"])
            self.assertFalse(kwargs["follow_redirects"])
            return httpx.Client(transport=httpx.MockTransport(handler), **kwargs)
        times = iter([NOW, NOW + timedelta(seconds=1)])
        with patch.dict(os.environ, {"NITRA_SIMULATION_API_KEY": KEY}), contextlib.redirect_stdout(io.StringIO()):
            ids = scenarios.send_realtime(
                scenario="stable", count=2, interval_seconds=1,
                now=lambda: next(times), sleep=lambda _: None, client_factory=factory,
            )
        self.assertEqual(ids, ["sim-1", "sim-2"])
        self.assertEqual([p["recordedAt"] for p in sent], [NOW.isoformat(), (NOW + timedelta(seconds=1)).isoformat()])
        self.assertTrue(all(p["sourceType"] == "simulation" for p in sent))

    def test_send_rejects_arbitrary_clock_and_remote_host(self):
        with patch.dict(os.environ, {"NITRA_SIMULATION_API_KEY": KEY}):
            with self.assertRaisesRegex(ValueError, "close to current"):
                scenarios.send_realtime(scenario="stable", count=1, now=lambda: NOW - timedelta(hours=6))
            with self.assertRaisesRegex(ValueError, "localhost"):
                scenarios.send_realtime(scenario="stable", base_url="https://evil.example")

    def test_missing_key_rejects_before_network(self):
        with patch.dict(os.environ, {"NITRA_SIMULATION_API_KEY": ""}):
            with self.assertRaisesRegex(scenarios.IngestError, "NITRA_SIMULATION_API_KEY"):
                scenarios.send_realtime(scenario="stable", count=1)

    def test_invalid_status_is_only_expected_for_deliberate_fault(self):
        statuses = []
        def handler(request):
            item = json.loads(request.content)
            invalid = any(m["parameterCode"] == "DO" and m["value"] < 0 for m in item["measurements"])
            statuses.append("invalid" if invalid else "valid")
            return httpx.Response(201, json={"readingId": str(len(statuses)), "receivedAt": NOW.isoformat(), "validationStatus": statuses[-1]})
        with patch.dict(os.environ, {"NITRA_SIMULATION_API_KEY": KEY}), contextlib.redirect_stdout(io.StringIO()):
            ids = scenarios.send_realtime(
                scenario="sensor_out_of_range", count=3, interval_seconds=1,
                now=lambda: datetime.now(timezone.utc), sleep=lambda _: None,
                client_factory=lambda **kwargs: httpx.Client(transport=httpx.MockTransport(handler), **kwargs),
            )
        self.assertEqual(len(ids), 3)
        self.assertEqual(statuses, ["valid", "invalid", "valid"])


if __name__ == "__main__":
    unittest.main()
