"""Research data-quality input gate: fail closed, no deployment claims."""

import csv
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from ai.forecasting.data_quality import assess_readiness, evaluate_dataset_at


class ReadinessGateTests(unittest.TestCase):
    def setUp(self):
        self.start = datetime(2024, 5, 24, 12)

    def rows(self, count=6, minutes=60, value_fn=None):
        value_fn = value_fn or (lambda i: 6.0 + 0.01 * i)
        return [
            {"timestamp": (self.start + timedelta(minutes=i * minutes)).isoformat(),
             "value": value_fn(i)}
            for i in range(count)
        ]

    def check(self, rows=None, *, minutes=60, as_of=None, **kwargs):
        if rows is None:
            rows = self.rows()
        if as_of is None:
            as_of = rows[-1]["timestamp"] if rows else self.start.isoformat()
        return assess_readiness(
            "DO", rows, as_of_source_local=as_of, interval_minutes=minutes,
            source_id="mock-device-1", source_unit="mg/L", unit_verified=True,
            time_basis_verified=True, verified_time_zone="Etc/UTC", **kwargs
        )

    def codes(self, report):
        return {reason["code"] for reason in report["reasons"]}

    def test_complete_verified_source_is_input_ready_not_deployment_ready(self):
        report = self.check()
        self.assertEqual(report["status"], "ready")
        self.assertTrue(report["inputQualityReady"])
        self.assertFalse(report["deploymentEligible"])
        self.assertFalse(report["modelValidationPassed"])
        self.assertTrue(report["researchOnly"])
        self.assertEqual(report["screening"]["missingHistoryPoints"], 0)
        self.assertEqual(report["reasons"], [])

    def test_unknown_unit_and_time_zone_never_become_ready(self):
        report = assess_readiness(
            "DO", self.rows(), as_of_source_local=self.rows()[-1]["timestamp"],
            interval_minutes=60, source_id="dataset", source_unit="g/ml_unverified"
        )
        self.assertEqual(report["status"], "degraded")
        self.assertFalse(report["inputQualityReady"])
        self.assertEqual(self.codes(report), {"UNIT_UNVERIFIED", "TIME_BASIS_UNVERIFIED"})

    def test_verified_wrong_unit_blocks(self):
        result = assess_readiness(
            "DO", self.rows(), as_of_source_local=self.rows()[-1]["timestamp"],
            interval_minutes=60, source_id="dataset", source_unit="g/ml", unit_verified=True,
            time_basis_verified=True, verified_time_zone="Etc/UTC"
        )
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("UNIT_MISMATCH", self.codes(result))

    def test_missing_source_id_blocks(self):
        report = assess_readiness(
            "DO", self.rows(), as_of_source_local=self.rows()[-1]["timestamp"],
            interval_minutes=60, source_id="", source_unit="mg/L", unit_verified=True,
            time_basis_verified=True, verified_time_zone="Etc/UTC"
        )
        self.assertIn("SOURCE_ID_MISSING", self.codes(report))
        self.assertEqual(report["status"], "unavailable")

    def test_verified_time_requires_timezone(self):
        report = assess_readiness(
            "DO", self.rows(), as_of_source_local=self.rows()[-1]["timestamp"],
            interval_minutes=60, source_id="d", source_unit="mg/L", unit_verified=True,
            time_basis_verified=True
        )
        self.assertEqual(report["status"], "unavailable")
        self.assertIn("TIME_ZONE_MISSING", self.codes(report))

    def test_missing_history_blocks_not_interpolates(self):
        rows = self.rows()
        rows.pop(-3)
        result = self.check(rows)
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("MISSING_HISTORY", self.codes(result))
        self.assertEqual(result["screening"]["missingHistoryPoints"], 1)

    def test_stale_latest_blocks(self):
        rows = self.rows()
        as_of = (datetime.fromisoformat(rows[-1]["timestamp"]) + timedelta(minutes=61)).isoformat()
        result = self.check(rows, as_of=as_of)
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("STALE_READING", self.codes(result))

    def test_future_reading_blocks(self):
        rows = self.rows()
        result = self.check(rows, as_of=rows[-2]["timestamp"])
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("FUTURE_OBSERVATION", self.codes(result))

    def test_duplicate_and_unsorted_readings_block(self):
        rows = self.rows()
        duplicate = self.check(rows + [rows[-1]])
        self.assertEqual(duplicate["status"], "unavailable")
        self.assertIn("TIMESTAMP_NOT_STRICTLY_INCREASING", self.codes(duplicate))
        reversed_rows = self.check(list(reversed(rows)), as_of=rows[-1]["timestamp"])
        self.assertIn("TIMESTAMP_NOT_STRICTLY_INCREASING", self.codes(reversed_rows))

    def test_nonfinite_string_bool_and_out_of_range_block(self):
        for invalid in (float("nan"), float("inf"), "6.0", True, 41.0, -1):
            with self.subTest(invalid=invalid):
                rows = self.rows()
                rows[3]["value"] = invalid
                report = self.check(rows)
                self.assertEqual(report["status"], "unavailable")
                self.assertTrue({"INVALID_VALUE", "VALUE_OUT_OF_RANGE"} & self.codes(report))

    def test_hourly_flatline_is_degraded(self):
        result = self.check(self.rows(value_fn=lambda _: 5.08))
        self.assertEqual(result["status"], "degraded")
        self.assertIn("SUSPECTED_FLATLINE", self.codes(result))
        self.assertEqual(result["screening"]["longestExactConstantRunSpanMinutes"], 300)

    def test_flatline_does_not_cross_timestamp_gap(self):
        rows = self.rows(value_fn=lambda _: 5.08)
        rows[3]["timestamp"] = (self.start + timedelta(hours=3, minutes=1)).isoformat()
        result = self.check(rows)
        self.assertIn("MISSING_HISTORY", self.codes(result))
        self.assertNotIn("SUSPECTED_FLATLINE", self.codes(result))

    def test_spike_is_degraded_and_rate_configurable(self):
        rows = self.rows(value_fn=lambda i: 6.0 if i < 3 else 21.0)
        flagged = self.check(rows)
        self.assertEqual(flagged["status"], "degraded")
        self.assertIn("SUSPECTED_SPIKE", self.codes(flagged))
        relaxed = self.check(rows, max_change_per_hour=16.0)
        self.assertEqual(relaxed["status"], "ready")

    def test_five_minute_flatline_needs_full_duration(self):
        for count, flagged in ((36, False), (37, True)):
            with self.subTest(count=count):
                rows = self.rows(count=count, minutes=5, value_fn=lambda _: 5.08)
                result = self.check(rows, minutes=5)
                self.assertEqual("SUSPECTED_FLATLINE" in self.codes(result), flagged)

    def test_five_minute_complete_context_is_ready(self):
        rows = self.rows(count=61, minutes=5)
        result = self.check(rows, minutes=5)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["screening"]["availableContextPoints"], 61)

    def test_sparse_context_degraded_even_with_six_valid_recent_values(self):
        rows = self.rows(count=6, minutes=5)
        result = self.check(rows, minutes=5)
        self.assertEqual(result["status"], "degraded")
        self.assertIn("SPARSE_CONTEXT", self.codes(result))
        self.assertEqual(result["screening"]["missingHistoryPoints"], 0)

    def test_no_readings_is_unavailable(self):
        result = self.check([], as_of=self.start.isoformat())
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("NO_READINGS", self.codes(result))

    def test_date_only_observation_is_rejected_not_assigned_midnight(self):
        rows = self.rows()
        rows[2]["timestamp"] = "2024-05-24"
        result = self.check(rows)
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("INVALID_TIMESTAMP", self.codes(result))

    def test_reject_aware_timestamps_not_inventing_utc(self):
        with self.assertRaisesRegex(ValueError, "source-local naive"):
            self.check(as_of="2024-05-24T17:00:00+07:00")

    def test_bad_options_fail_loudly(self):
        for args in ({"max_change_per_hour": float("nan")},
                     {"flatline_minutes": 300, "context_minutes": 240},
                     {"max_age_minutes": -1}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.check(**args)

    def test_monteria_normalized_csv_loader_keeps_unknown_provenance(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "hourly.csv"
            with path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(("timestamp", "DO", "PH", "TEMPERATURE"))
                for row in self.rows():
                    writer.writerow((row["timestamp"], row["value"], 7.1, 28))
            report = evaluate_dataset_at("monteria", path, "DO")
            self.assertEqual(report["status"], "degraded")
            self.assertFalse(report["source"]["unitVerified"])
            self.assertFalse(report["source"]["timeBasisVerified"])
            self.assertEqual(report["sourceLoaderAudit"]["rawRows"], 6)
            self.assertEqual(len(report["sourceSha256"]), 64)


if __name__ == "__main__":
    unittest.main()
