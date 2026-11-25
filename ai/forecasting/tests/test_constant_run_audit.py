"""Constant-run screening stays aligned, immutable and research-only."""

import copy
import csv
import json
import math
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from ai.forecasting.constant_run_audit import (
    _coobserved_interval,
    audit_coverage_runs,
    constant_runs,
    main,
    parameter_run_audit,
)
from ai.forecasting.forecast_coverage import AUDIT_SCHEMA, measurement_audit
from ai.forecasting.transfer_validation import _checksum


def _make_coverage(source, target, *, step=300):
    return {
        "schemaVersion": AUDIT_SCHEMA,
        "researchOnly": True,
        "deploymentEligible": False,
        "derivedFrom": {"historyIntervalMinutes": step // 60},
        "provenance": {
            "source": {"pondId": "P3", "sha256": "a" * 64, "loaderAudit": {}},
            "target": {"pondId": "P4", "sha256": "b" * 64, "loaderAudit": {}},
        },
        "measurements": {
            label: {parameter: measurement_audit(data.get(parameter, {}), step_seconds=step)
                    for parameter in ("DO", "PH", "TEMPERATURE", "SALINITY")}
            for label, data in (("source", source), ("target", target))
        },
    }


def _audit(source, target, coverage=None):
    return audit_coverage_runs(
        coverage or _make_coverage(source, target), source, target,
        source_id="P3", target_id="P4", source_sha256="a" * 64,
        target_sha256="b" * 64, step_seconds=300,
    )


class ConstantRuns(unittest.TestCase):
    def test_gap_breaks_same_value_and_observations_remain_unchanged(self):
        values = {0: 2.0, 300: 2.0, 600: 2.0, 1200: 2.0, 1500: 2.0,
                  1800: 3.0}
        original = values.copy()
        runs = constant_runs(values, step_seconds=300)
        self.assertEqual([x["buckets"] for x in runs], [3, 2, 1])
        self.assertEqual([x["start"] for x in runs], [0, 1200, 1800])
        self.assertEqual(values, original)

    def test_full_maximal_run_and_edge_threshold(self):
        values = {i * 300: 5.0 for i in range(36)}
        result = parameter_run_audit({"DO": values}, "DO", step_seconds=300)
        self.assertEqual(result["longConstantRuns"], 1)
        self.assertEqual(result["longRunBuckets"], 36)
        self.assertEqual(result["pastOnlyFlaggedOrigins"], 1)
        run = result["topRuns"][0]
        self.assertEqual(run["sampleCoverageMinutes"], 180)
        self.assertEqual(run["elapsedBetweenFirstAndLastMinutes"], 175)

    def test_future_readings_do_not_flag_prior_origins(self):
        values = {i * 300: 5.0 for i in range(35)}
        result = parameter_run_audit({"DO": values}, "DO", step_seconds=300)
        self.assertEqual(result["pastOnlyFlaggedOrigins"], 0)
        values[35 * 300] = 5.0
        result = parameter_run_audit({"DO": values}, "DO", step_seconds=300)
        self.assertEqual(result["pastOnlyFlaggedOrigins"], 1)
        values[36 * 300] = 5.0
        result = parameter_run_audit({"DO": values}, "DO", step_seconds=300)
        self.assertEqual(result["pastOnlyFlaggedOrigins"], 2)
        values[37 * 300] = 6.0
        result = parameter_run_audit({"DO": values}, "DO", step_seconds=300)
        self.assertEqual(result["pastOnlyFlaggedOrigins"], 2)

    def test_equal_across_gap_does_not_create_long_run(self):
        values = {i * 300: 5.0 for i in range(35)}
        values.update({i * 300: 5.0 for i in range(36, 71)})
        result = parameter_run_audit({"DO": values}, "DO", step_seconds=300)
        self.assertEqual(result["longConstantRuns"], 0)
        self.assertEqual(result["longestRunSampleCoverageMinutes"], 175)

    def test_hourly_step_and_missing_parameter(self):
        values = {i * 3600: 8.0 for i in range(4)}
        result = parameter_run_audit({"PH": values}, "PH", step_seconds=3600)
        self.assertEqual(result["pastOnlyFlaggedOrigins"], 2)
        self.assertEqual(result["topRuns"][0]["sampleCoverageMinutes"], 240)
        absent = parameter_run_audit({}, "SALINITY", step_seconds=3600)
        self.assertEqual(absent["status"], "missing_observations")
        self.assertIsNone(absent["longRunBucketFractionOfObserved"])
        self.assertEqual(absent["topRuns"], [])

    def test_longest_run_report_limited_without_changing_totals(self):
        values = {}
        for run in range(3):
            values.update({(run * 40 + i) * 300: 5.0 + run for i in range(36)})
        result = parameter_run_audit({"DO": values}, "DO", step_seconds=300, max_runs=2)
        self.assertEqual(result["longConstantRuns"], 3)
        self.assertEqual(result["longRunBuckets"], 108)
        self.assertEqual(result["pastOnlyFlaggedOrigins"], 3)
        self.assertTrue(result["topRunsTruncated"])
        self.assertEqual(len(result["topRuns"]), 2)
        self.assertLess(result["topRuns"][0]["startSourceLocalLabel"],
                        result["topRuns"][1]["startSourceLocalLabel"])

    def test_off_grid_ignored_but_nonfinite_and_invalid_rejected(self):
        values = {0: 1.0, 300: 1.0, 301: 2.0}
        self.assertEqual(constant_runs(values, step_seconds=300)[0]["buckets"], 2)
        for bad in ({0: math.nan}, {0: math.inf}, {"x": 5.0}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                constant_runs(bad, step_seconds=300)
        with self.assertRaises(ValueError):
            constant_runs({}, step_seconds=600)
        with self.assertRaises(ValueError):
            parameter_run_audit({}, "DO", step_seconds=0)
        with self.assertRaises(ValueError):
            parameter_run_audit({"DO": {0: 5.0}}, "DO", step_seconds=300,
                                minimum_minutes=7)
        with self.assertRaises(ValueError):
            parameter_run_audit({}, "DO", step_seconds=300, max_runs=101)


class AlignedOtherSensors(unittest.TestCase):
    def test_varied_ph_during_constant_do_interval(self):
        records = {"DO": {i * 300: 5.0 for i in range(40)},
                   "PH": {i * 300: 7.0 + i / 100 for i in range(40)},
                   "TEMPERATURE": {i * 300: 24.0 for i in range(40)}}
        result = parameter_run_audit(records, "DO", step_seconds=300)
        other = result["topRuns"][0]["otherParametersAtSameTimestamps"]
        self.assertEqual(other["PH"]["observation"], "varied_during_interval")
        self.assertEqual(other["PH"]["distinctObservedValues"], 40)
        self.assertEqual(other["PH"]["changedAdjacentPairs"], 39)
        self.assertEqual(other["TEMPERATURE"]["observation"], "constant_in_observed_buckets")
        self.assertEqual(other["SALINITY"]["observation"], "no_aligned_observations")
        self.assertEqual(other["SALINITY"]["alignedCoveragePercent"], 0)

    def test_gaps_reduce_alignment_coverage_without_filling(self):
        observed = {0: 7.0, 600: 8.0, 900: 8.0}
        result = _coobserved_interval(observed, start=0, end=900, step_seconds=300)
        self.assertEqual(result["expectedAlignedBuckets"], 4)
        self.assertEqual(result["observedAlignedBuckets"], 3)
        self.assertEqual(result["alignedCoveragePercent"], 75)
        self.assertEqual(result["changedAdjacentPairs"], 0)
        self.assertEqual(result["observation"], "varied_during_interval")
        insufficient = _coobserved_interval({0: 7.0}, start=0, end=900, step_seconds=300)
        self.assertEqual(insufficient["observation"], "insufficient_observations")


class CoverageIntegrity(unittest.TestCase):
    def setUp(self):
        self.source = {"DO": {i * 300: 5.0 for i in range(40)},
                       "PH": {i * 300: 7 + i / 100 for i in range(40)}}
        self.target = {"DO": {i * 300: 6.0 for i in range(42)}}
        self.coverage = _make_coverage(self.source, self.target)

    def test_research_only_and_all_parameters(self):
        result = _audit(self.source, self.target, self.coverage)
        self.assertTrue(result["researchOnly"])
        self.assertFalse(result["deploymentEligible"])
        self.assertEqual(set(result["results"]["source"]), {"DO", "PH", "TEMPERATURE", "SALINITY"})
        self.assertEqual(result["results"]["source"]["DO"]["pastOnlyFlaggedOrigins"], 5)
        self.assertEqual(result["results"]["source"]["SALINITY"]["status"], "missing_observations")

    def test_changed_measurements_rejected_even_if_sha_labels_stale(self):
        altered = copy.deepcopy(self.target)
        altered["DO"][20 * 300] = 7
        with self.assertRaisesRegex(ValueError, "measurement summary differs"):
            _audit(self.source, altered, self.coverage)

    def test_hash_or_identity_mismatch_rejected(self):
        with self.assertRaisesRegex(ValueError, "SHA256 mismatch"):
            audit_coverage_runs(self.coverage, self.source, self.target,
                                source_id="P3", target_id="P4", source_sha256="c" * 64,
                                target_sha256="b" * 64, step_seconds=300)
        with self.assertRaisesRegex(ValueError, "Source and target datasets must be distinct"):
            audit_coverage_runs(self.coverage, self.source, self.target,
                                source_id="P3", target_id="P3", source_sha256="a" * 64,
                                target_sha256="b" * 64, step_seconds=300)

    def test_loader_audit_and_cadence_integrity(self):
        with self.assertRaisesRegex(ValueError, "loader audit mismatch"):
            audit_coverage_runs(self.coverage, self.source, self.target,
                                source_id="P3", target_id="P4", source_sha256="a" * 64,
                                target_sha256="b" * 64, step_seconds=300,
                                source_loader_audit={"unexpected": True})
        with self.assertRaisesRegex(ValueError, "cadence differs"):
            audit_coverage_runs(self.coverage, self.source, self.target,
                                source_id="P3", target_id="P4", source_sha256="a" * 64,
                                target_sha256="b" * 64, step_seconds=3600)
        changed = copy.deepcopy(self.coverage)
        changed["deploymentEligible"] = True
        with self.assertRaisesRegex(ValueError, "research-only"):
            _audit(self.source, self.target, changed)


class HourlyCli(unittest.TestCase):
    def test_cli_uses_unchanged_hourly_files_and_matching_coverage(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            a_path, b_path = root / "a.csv", root / "b.csv"
            coverage_path = root / "coverage.json"
            output_path = root / "runs.json"
            for path, offset in ((a_path, 0), (b_path, 1)):
                with path.open("w", newline="", encoding="utf-8") as file:
                    writer = csv.writer(file)
                    writer.writerow(["timestamp", "DO", "PH", "TEMPERATURE", "SALINITY"])
                    for hour in range(8):
                        value = 5.0 + offset if hour < 6 else 6.0 + offset
                        writer.writerow([(datetime(2024, 1, 1) + timedelta(hours=hour)).isoformat(),
                                         value, 7 + hour / 100, 23 + hour / 10, 18])
            from ai.forecasting.experiment import load_monteria
            from ai.forecasting.forecast_coverage import measurement_audit
            left, left_loader = load_monteria(a_path)
            right, right_loader = load_monteria(b_path)
            coverage = {
                "schemaVersion": AUDIT_SCHEMA, "researchOnly": True,
                "deploymentEligible": False,
                "derivedFrom": {"historyIntervalMinutes": 60},
                "provenance": {
                    "source": {"pondId": str(a_path.resolve()), "sha256": _checksum(a_path),
                               "loaderAudit": left_loader},
                    "target": {"pondId": str(b_path.resolve()), "sha256": _checksum(b_path),
                               "loaderAudit": right_loader},
                },
                "measurements": {
                    side: {p: measurement_audit(data.get(p, {}), step_seconds=3600)
                           for p in ("DO", "PH", "TEMPERATURE", "SALINITY")}
                    for side, data in (("source", left), ("target", right))
                },
            }
            coverage_path.write_text(json.dumps(coverage), encoding="utf-8")
            original_coverage = coverage_path.read_bytes()
            original_source = a_path.read_bytes()
            main(["--dataset", "hourly", "--source", str(a_path), "--target", str(b_path),
                  "--coverage", str(coverage_path), "--output", str(output_path)])
            report = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(report["results"]["source"]["DO"]["longConstantRuns"], 1)
            self.assertEqual(report["results"]["source"]["DO"]["pastOnlyFlaggedOrigins"], 4)
            self.assertEqual(report["provenance"]["coverageSha256"], _checksum(coverage_path))
            self.assertEqual(coverage_path.read_bytes(), original_coverage)
            self.assertEqual(a_path.read_bytes(), original_source)
            with self.assertRaises(SystemExit):
                main(["--dataset", "hourly", "--source", str(a_path), "--target", str(b_path),
                      "--coverage", str(coverage_path), "--output", str(coverage_path)])


class KaggleCli(unittest.TestCase):
    def test_kaggle_zip_read_only_sha_and_same_timestamp_variation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive_path = root / "ponds.zip"
            coverage_path = root / "coverage.json"
            output_path = root / "constant.json"
            for_p3 = ["created_at,Dissolved Oxygen(g/ml),PH,Temperature(C)"]
            for_p4 = ["created_at,Dissolved Oxygen(g/ml),PH,Temperature(C)"]
            start = datetime(2024, 1, 1)
            for index in range(50):
                stamp = (start + timedelta(minutes=5 * index)).isoformat() + " CET"
                for_p3.append(f"{stamp},5.00000,{7 + index / 100:.3f},24.0")
                for_p4.append(f"{stamp},{6 + index / 100:.3f},7.000,25.0")
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("IoTPond3.csv", "\n".join(for_p3) + "\n")
                archive.writestr("IoTPond4.csv", "\n".join(for_p4) + "\n")
            from ai.forecasting.experiment import load_kaggle
            p3, loader3 = load_kaggle(archive_path, "IoTPond3.csv")
            p4, loader4 = load_kaggle(archive_path, "IoTPond4.csv")
            coverage = _make_coverage(p3, p4)
            coverage["provenance"]["source"] = {
                "pondId": "IoTPond3.csv", "sha256": _checksum(archive_path, "IoTPond3.csv"),
                "loaderAudit": loader3,
            }
            coverage["provenance"]["target"] = {
                "pondId": "IoTPond4.csv", "sha256": _checksum(archive_path, "IoTPond4.csv"),
                "loaderAudit": loader4,
            }
            coverage_path.write_text(json.dumps(coverage), encoding="utf-8")
            original = archive_path.read_bytes()
            main(["--dataset", "kaggle", "--input", str(archive_path),
                  "--coverage", str(coverage_path), "--output", str(output_path)])
            report = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(report["results"]["source"]["DO"]["longConstantRuns"], 1)
            ph = report["results"]["source"]["DO"]["topRuns"][0][
                "otherParametersAtSameTimestamps"]["PH"]
            self.assertEqual(ph["observation"], "varied_during_interval")
            self.assertEqual(ph["observedAlignedBuckets"], 50)
            self.assertEqual(report["results"]["source"]["SALINITY"]["status"],
                             "missing_observations")
            self.assertEqual(archive_path.read_bytes(), original)
            with zipfile.ZipFile(archive_path, "r") as archive:
                p3_bytes = archive.read("IoTPond3.csv")
                p4_bytes = archive.read("IoTPond4.csv")
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("IoTPond3.csv", p3_bytes.replace(b"5.00000", b"5.10000", 1))
                archive.writestr("IoTPond4.csv", p4_bytes)
            with self.assertRaises(SystemExit):
                main(["--dataset", "kaggle", "--input", str(archive_path),
                      "--coverage", str(coverage_path), "--output", str(output_path)])


if __name__ == "__main__":
    unittest.main()
