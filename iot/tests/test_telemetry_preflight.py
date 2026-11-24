"""Contract tests for read-only historical telemetry quality diagnostics."""

import copy
import json
import unittest
from datetime import datetime, timedelta, timezone

import httpx

from iot.telemetry_preflight import (
    PARAMETERS,
    PreflightError,
    evaluate_history,
    fetch_history,
    history_url,
    run_preflight,
)

NOW = datetime(2026, 11, 25, 3, 0, tzinfo=timezone.utc)


def history(*, count=37, interval=5, parameter="DO", source="iot", value=5.0, now=NOW,
            with_identity=False, source_id=None):
    return [
        {
            "readingId": f"reading-{i}", "parameterCode": parameter,
            "value": value + i * 0.01, "unit": {"DO": "mg/L", "PH": None, "TEMPERATURE": "°C", "SALINITY": "ppt"}[parameter],
            "recordedAt": (now - timedelta(minutes=i * interval)).isoformat(),
            "sourceType": source, "validationStatus": "valid",
            **({"deviceId": (source_id or "SEN-001") if source == "iot" else None,
                "sourceIdentifier": (source_id or "SIM-001") if source != "iot" else None}
               if with_identity else {}),
        }
        for i in range(count)
    ]


def quality(rows, parameter="DO", **kwargs):
    return evaluate_history(rows, parameter, as_of=kwargs.pop("as_of", NOW),
                            interval_minutes=kwargs.pop("interval_minutes", 5),
                            max_age_minutes=kwargs.pop("max_age_minutes", 15),
                            tolerance_seconds=kwargs.pop("tolerance_seconds", 60), **kwargs)


class PreflightEvaluationTests(unittest.TestCase):
    def test_valid_iot_data_remains_degraded_without_device_provenance(self):
        result = quality(history())
        self.assertEqual(result["inputStatus"], "degraded")
        self.assertEqual(result["contextCoverage"], 1.0)
        self.assertEqual(result["matchedHistoryPoints"], 6)
        self.assertEqual(result["reasonCodes"], ["SOURCE_IDENTITY_UNAVAILABLE"])
        self.assertFalse(result["deploymentEligible"])
        self.assertEqual(result["predictionStatus"], "unavailable")

    def test_consistent_iot_identity_is_structurally_ready_not_deployable(self):
        result = quality(history(with_identity=True))
        self.assertEqual(result["inputStatus"], "ready")
        self.assertTrue(result["sourceIdentityAvailable"])
        self.assertTrue(result["sourceIdentityConsistent"])
        self.assertEqual(result["sourceIds"], ["SEN-001"])
        self.assertFalse(result["sourceIdentityVerified"])
        self.assertFalse(result["deploymentEligible"])
        self.assertEqual(result["predictionStatus"], "unavailable")

    def test_two_registered_devices_cannot_be_combined(self):
        rows = history(with_identity=True)
        rows[1]["deviceId"] = "SEN-002"
        result = quality(rows)
        self.assertEqual(result["inputStatus"], "unavailable")
        self.assertIn("MIXED_SOURCE_IDENTITIES", result["reasonCodes"])
        self.assertEqual(result["sourceIds"], ["SEN-001", "SEN-002"])

    def test_same_type_simulator_identity_change_rejected(self):
        rows = history(source="simulation", with_identity=True)
        rows[3]["sourceIdentifier"] = "SIM-OTHER"
        self.assertIn("MIXED_SOURCE_IDENTITIES", quality(rows)["reasonCodes"])

    def test_expected_source_identity_matches(self):
        result = quality(history(with_identity=True), expected_source_type="iot",
                         expected_source_id="SEN-001")
        self.assertTrue(result["sourceIdentityMatchesExpected"])
        self.assertEqual(result["inputStatus"], "ready")

    def test_expected_source_mismatch_blocks(self):
        result = quality(history(with_identity=True), expected_source_type="iot",
                         expected_source_id="SEN-OTHER")
        self.assertFalse(result["sourceIdentityMatchesExpected"])
        self.assertIn("EXPECTED_SOURCE_ID_MISMATCH", result["reasonCodes"])
        self.assertEqual(result["inputStatus"], "unavailable")

    def test_old_api_with_expected_identity_is_unverifiable(self):
        result = quality(history(), expected_source_type="iot", expected_source_id="SEN-001")
        self.assertEqual(result["inputStatus"], "degraded")
        self.assertIsNone(result["sourceIdentityMatchesExpected"])
        self.assertIn("EXPECTED_SOURCE_ID_UNCHECKABLE", result["reasonCodes"])

    def test_wrong_identity_field_fails_closed(self):
        rows = history(with_identity=True)
        rows[0]["sourceIdentifier"] = "SIM-001"
        self.assertIn("MALFORMED_SOURCE_IDENTITY", quality(rows)["reasonCodes"])

    def test_non_string_identity_rejected(self):
        rows = history(with_identity=True)
        rows[0]["deviceId"] = 42
        with self.assertRaisesRegex(ValueError, "identity type"):
            quality(rows)

    def test_blank_identity_is_not_treated_as_available(self):
        rows = history(with_identity=True)
        rows[0]["deviceId"] = "   "
        result = quality(rows)
        self.assertFalse(result["sourceIdentityAvailable"])
        self.assertIn("SOURCE_IDENTITY_UNAVAILABLE", result["reasonCodes"])

    def test_run_preflight_with_expected_identity_uses_authenticated_get(self):
        def factory(**kwargs):
            return httpx.Client(transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={"readings": history(with_identity=True)})
            ), **kwargs)
        result = run_preflight(base_url="http://localhost:8002", pond_id="P001",
                               parameters=("DO",), token="private-token",
                               expected_source_type="iot", expected_source_id="SEN-001",
                               as_of=NOW, client_factory=factory)
        self.assertTrue(result["parameters"]["DO"]["sourceIdentityMatchesExpected"])
        self.assertEqual(result["parameters"]["DO"]["inputStatus"], "ready")
        self.assertEqual(result["predictionStatus"], "unavailable")
        self.assertFalse(result["deploymentEligible"])

    def test_expected_type_and_id_must_be_supplied_together(self):
        with self.assertRaisesRegex(ValueError, "provided together"):
            quality(history(with_identity=True), expected_source_type="iot")

    def test_simulation_with_identity_always_degraded(self):
        result = quality(history(source="simulation", with_identity=True))
        self.assertIn("SIMULATION_SOURCE", result["reasonCodes"])
        self.assertNotIn("SOURCE_IDENTITY_UNAVAILABLE", result["reasonCodes"])
        self.assertEqual(result["inputStatus"], "degraded")

    def test_missing_recent_history_unavailable(self):
        rows = history()
        del rows[2]
        result = quality(rows)
        self.assertEqual(result["inputStatus"], "unavailable")
        self.assertIn("MISSING_REQUIRED_HISTORY", result["reasonCodes"])

    def test_stale_unavailable(self):
        result = quality(history(now=NOW - timedelta(hours=1)))
        self.assertIn("STALE_READING", result["reasonCodes"])
        self.assertEqual(result["inputStatus"], "unavailable")

    def test_future_reading_unavailable(self):
        rows = history(now=NOW + timedelta(minutes=3))
        self.assertIn("FUTURE_READING", quality(rows)["reasonCodes"])

    def test_duplicate_timestamp_unavailable(self):
        rows = history()
        duplicate = copy.deepcopy(rows[0])
        duplicate["readingId"] = "another-reading"
        rows.append(duplicate)
        self.assertIn("DUPLICATE_TIMESTAMP", quality(rows)["reasonCodes"])

    def test_simulator_never_approves_deployment(self):
        result = quality(history(source="simulation"))
        self.assertIn("SIMULATION_SOURCE", result["reasonCodes"])
        self.assertFalse(result["deploymentEligible"])

    def test_manual_never_approves_deployment(self):
        self.assertIn("MANUAL_SOURCE", quality(history(source="manual"))["reasonCodes"])

    def test_mixed_source_types_not_combined(self):
        rows = history()
        rows[1]["sourceType"] = "simulation"
        self.assertIn("MIXED_SOURCE_TYPES", quality(rows)["reasonCodes"])
        self.assertEqual(quality(rows)["inputStatus"], "unavailable")

    def test_wrong_unit_unavailable(self):
        rows = history()
        rows[0]["unit"] = "g/mL"
        self.assertIn("UNIT_MISMATCH", quality(rows)["reasonCodes"])

    def test_null_ph_unit_accepted(self):
        result = quality(history(parameter="PH", value=7.0), parameter="PH")
        self.assertNotIn("UNIT_MISMATCH", result["reasonCodes"])

    def test_wrong_ph_unit_unavailable(self):
        rows = history(parameter="PH", value=7.0)
        rows[2]["unit"] = "pH"
        self.assertIn("UNIT_MISMATCH", quality(rows, parameter="PH")["reasonCodes"])

    def test_invalid_status_unavailable(self):
        rows = history()
        rows[0]["validationStatus"] = "invalid"
        self.assertIn("INVALID_OR_PENDING_READING", quality(rows)["reasonCodes"])

    def test_pending_status_unavailable(self):
        rows = history()
        rows[0]["validationStatus"] = "pending"
        self.assertIn("INVALID_OR_PENDING_READING", quality(rows)["reasonCodes"])

    def test_bad_value_range_unavailable(self):
        rows = history()
        rows[0]["value"] = -1.0
        self.assertIn("OUTSIDE_ENGINEERING_RANGE", quality(rows)["reasonCodes"])

    def test_flatline_flag(self):
        rows = history(value=5)
        for row in rows:
            row["value"] = 5.08
        result = quality(rows)
        self.assertIn("SUSPECTED_FLATLINE", result["reasonCodes"])
        self.assertGreaterEqual(result["longestConstantRunMinutes"], 180)

    def test_spike_flag(self):
        rows = history()
        rows[8]["value"] = 20.0
        result = quality(rows)
        self.assertIn("SUSPECTED_SPIKE", result["reasonCodes"])
        self.assertGreater(result["suspectedSpikes"], 0)

    def test_too_little_context_degraded_not_ready(self):
        result = quality(history(count=6))
        self.assertIn("CONTEXT_INCOMPLETE", result["reasonCodes"])
        self.assertNotIn("MISSING_REQUIRED_HISTORY", result["reasonCodes"])
        self.assertEqual(result["inputStatus"], "degraded")

    def test_hourly_cadence_passes_six_points(self):
        result = quality(history(count=6, interval=60), interval_minutes=60, max_age_minutes=75)
        self.assertEqual(result["matchedHistoryPoints"], 6)
        self.assertNotIn("MISSING_REQUIRED_HISTORY", result["reasonCodes"])

    def test_cadence_mismatch_unavailable(self):
        result = quality(history(count=37, interval=1))
        self.assertIn("CADENCE_MISMATCH", result["reasonCodes"])
        self.assertEqual(result["inputStatus"], "unavailable")

    def test_three_two_second_simulator_posts_are_not_a_five_minute_series(self):
        rows = history(count=3, source="simulation")
        for i, row in enumerate(rows):
            row["recordedAt"] = (NOW - timedelta(seconds=i * 2)).isoformat()
        result = quality(rows)
        self.assertEqual(result["inputStatus"], "unavailable")
        self.assertIn("MISSING_REQUIRED_HISTORY", result["reasonCodes"])
        self.assertIn("CADENCE_MISMATCH", result["reasonCodes"])
        self.assertIn("SIMULATION_SOURCE", result["reasonCodes"])

    def test_one_parameter_unsafe_does_not_affect_another(self):
        good_ph = quality(history(parameter="PH", value=7.1), parameter="PH")
        bad_do = quality(history(count=2), parameter="DO")
        self.assertEqual(good_ph["inputStatus"], "degraded")
        self.assertEqual(bad_do["inputStatus"], "unavailable")

    def test_timezone_normalized(self):
        rows = history()
        for row in rows:
            utc = datetime.fromisoformat(row["recordedAt"])
            row["recordedAt"] = utc.astimezone(timezone(timedelta(hours=7))).isoformat()
        self.assertEqual(quality(rows)["matchedHistoryPoints"], 6)

    def test_rejects_naive_timestamp(self):
        rows = history()
        rows[0]["recordedAt"] = "2026-11-25T03:00:00"
        with self.assertRaisesRegex(ValueError, "timezone offset"):
            quality(rows)

    def test_rejects_nan(self):
        rows = history()
        rows[0]["value"] = float("nan")
        with self.assertRaisesRegex(ValueError, "non-finite"):
            quality(rows)

    def test_rejects_unexpected_parameter(self):
        rows = history()
        rows[0]["parameterCode"] = "PH"
        with self.assertRaisesRegex(ValueError, "Unexpected parameter"):
            quality(rows)

    def test_rejects_oversized_response(self):
        with self.assertRaisesRegex(ValueError, "Unexpected monitoring history"):
            quality(history(count=101))

    def test_rejects_bad_tolerance(self):
        with self.assertRaisesRegex(ValueError, "less than half"):
            quality(history(), tolerance_seconds=150)

    def test_no_readings_unavailable(self):
        result = quality([])
        self.assertEqual(result["inputStatus"], "unavailable")
        self.assertIn("NO_READINGS", result["reasonCodes"])


class PreflightHTTPTests(unittest.TestCase):
    def test_only_authenticated_gets_and_no_prediction_write(self):
        calls = []

        def handler(request):
            calls.append(request)
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.headers["Authorization"], "Bearer example-private-token")
            self.assertIn("/api/v1/ponds/P001/readings", request.url.path)
            parameter = request.url.params["parameterCode"]
            self.assertEqual(request.url.params["limit"], "100")
            self.assertIn(parameter, PARAMETERS)
            return httpx.Response(200, json={"readings": history(parameter=parameter, value=7.0)})

        def factory(**kwargs):
            self.assertFalse(kwargs["trust_env"])
            self.assertFalse(kwargs["follow_redirects"])
            return httpx.Client(transport=httpx.MockTransport(handler), **kwargs)

        result = run_preflight(base_url="http://localhost:8002", pond_id="P001",
                               parameters=PARAMETERS, token="example-private-token",
                               as_of=NOW, client_factory=factory)
        self.assertEqual(len(calls), 4)
        self.assertEqual(result["predictionStatus"], "unavailable")
        self.assertFalse(result["deploymentEligible"])
        self.assertEqual(result["deploymentBlockers"], [
            "NO_APPROVED_OPERATIONAL_MODEL", "PHYSICAL_SENSOR_PROVENANCE_NOT_VERIFIED",
        ])
        self.assertEqual(set(result["parameters"]), set(PARAMETERS))
        serialized = json.dumps(result)
        self.assertNotIn("example-private-token", serialized)

    def test_http_unauthorized_is_sanitized(self):
        with httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(401, text="bearer was secret!"))) as client:
            with self.assertRaises(PreflightError) as ctx:
                fetch_history(client, "http://localhost:8002/api/v1/ponds/P001/readings", "DO", "secret")
        self.assertEqual(str(ctx.exception), "Monitoring history request failed: HTTP 401")
        self.assertNotIn("secret", str(ctx.exception))

    def test_invalid_json_is_sanitized(self):
        with httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, text="not json"))) as client:
            with self.assertRaises(PreflightError):
                fetch_history(client, "http://localhost:8002/api/v1/ponds/P001/readings", "DO", "token")

    def test_remote_host_and_path_rejected(self):
        for origin in ("https://evil.example", "http://localhost:8002/unsafe", "http://foo@localhost:8002"):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                history_url(origin, "P001")

    def test_missing_token_no_http(self):
        with self.assertRaisesRegex(PreflightError, "NITRA_MONITORING_TOKEN"):
            run_preflight(base_url="http://localhost:8002", pond_id="P001",
                          parameters=("DO",), token="")

    def test_malformed_history_api_not_logged(self):
        def factory(**kwargs):
            return httpx.Client(transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={"readings": [{"sourceType": "iot"}]})), **kwargs)
        with self.assertRaises(PreflightError) as ctx:
            run_preflight(base_url="http://localhost:8002", pond_id="P001",
                          parameters=("DO",), token="not-printed", as_of=NOW,
                          client_factory=factory)
        self.assertNotIn("not-printed", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
