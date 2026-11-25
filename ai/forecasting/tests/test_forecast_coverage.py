"""Research data-quality and independently counted retrospective coverage."""

import copy
import csv
import json
import math
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from ai.forecasting.forecast_coverage import (
    audit_experiment,
    horizon_coverage,
    main,
    measurement_audit,
)
from ai.forecasting.horizon_features import build_horizon_windows
from ai.forecasting.multi_horizon import evaluate_multi_horizon
from ai.forecasting.tests.test_multi_horizon import cheap_models, histories


def _paired(hour_count=440):
    source, target = histories(count=hour_count, salinity=False)
    with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", cheap_models):
        report = evaluate_multi_horizon(source, target, source_id="P3", target_id="P4",
                                        step_seconds=3600, horizons=(1, 6, 24),
                                        selection_method="walk_forward")
    report["source"]["sha256"] = "a" * 64
    report["target"]["sha256"] = "b" * 64
    return source, target, report


def _audit(source, target, report):
    return audit_experiment(report, source, target,
                            source_id="P3", target_id="P4",
                            source_sha256="a" * 64, target_sha256="b" * 64,
                            step_seconds=3600)


class AcceptedMeasurements(unittest.TestCase):
    def test_empty_parameter_is_explicitly_missing(self):
        report = measurement_audit({}, step_seconds=300)
        self.assertEqual(report["status"], "missing_observations")
        self.assertIsNone(report["equalConsecutiveFraction"])
        self.assertEqual(report["observedBuckets"], 0)

    def test_gaps_equal_values_and_longest_contiguous_run(self):
        report = measurement_audit({0: 5.0, 300: 5.0, 600: 5.0, 1500: 5.0,
                                    1800: 4.0}, step_seconds=300)
        self.assertEqual(report["observedBuckets"], 5)
        self.assertEqual(report["expectedBucketsWithinSpan"], 7)
        self.assertEqual(report["unobservedBucketsWithinSpan"], 2)
        self.assertEqual(report["largestGapMissingBuckets"], 2)
        self.assertEqual(report["consecutivePairs"], 3)
        self.assertEqual(report["equalConsecutivePairs"], 2)
        self.assertEqual(report["longestIdenticalRunBuckets"], 3)
        self.assertEqual(report["longestIdenticalRunMinutes"], 15)

    def test_equal_readings_across_gaps_not_counted_as_consecutive(self):
        audit = measurement_audit({0: 1, 7200: 1}, step_seconds=3600)
        self.assertEqual(audit["consecutivePairs"], 0)
        self.assertEqual(audit["longestIdenticalRunBuckets"], 1)
        self.assertIsNone(audit["equalConsecutiveFraction"])

    def test_off_grid_observations_are_separate(self):
        audit = measurement_audit({0: 1.0, 5: 2.0, 3600: 3.0}, step_seconds=3600)
        self.assertEqual(audit["offGridObservations"], 1)
        self.assertEqual(audit["observedBuckets"], 2)

    def test_nonfinite_and_bad_timestamps_rejected(self):
        for values in ({0: float("nan")}, {"bad": 1.0}, {0: float("inf")}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                measurement_audit(values, step_seconds=3600)


class ExactWindowCoverage(unittest.TestCase):
    def test_past_features_and_future_labels_are_separate(self):
        data = {"DO": {i * 3600: 5.0 for i in range(50)}}
        row = horizon_coverage(data, "DO", step_seconds=3600, horizon_hours=1)
        self.assertEqual(row["observedOrigins"], 50)
        self.assertEqual(row["pastOnlyFeatureReadyOrigins"], 26)
        self.assertEqual(row["futureLabelAvailableOrigins"], 49)
        self.assertEqual(row["retrospectivelyScorableOrigins"], 25)
        self.assertEqual(row["excludedMissingTargetHistory"], 24)
        self.assertEqual(row["excludedMissingFutureLabel"], 1)
        self.assertEqual(row["excludedMissingAuxiliaryHistory"], 0)
        self.assertEqual(row["retrospectiveCoveragePctOfObservedOrigins"], 50)

    def test_twenty_four_hour_labels_reduce_scorable_not_past_coverage(self):
        data = {"DO": {i * 3600: 5.0 for i in range(50)}}
        row = horizon_coverage(data, "DO", step_seconds=3600, horizon_hours=24)
        self.assertEqual(row["pastOnlyFeatureReadyOrigins"], 26)
        self.assertEqual(row["retrospectivelyScorableOrigins"], 2)
        self.assertEqual(row["excludedMissingFutureLabel"], 24)

    def test_missing_history_excluded_without_imputation(self):
        data = {"DO": {i * 3600: 5.0 for i in range(50)}}
        del data["DO"][10 * 3600]
        row = horizon_coverage(data, "DO", step_seconds=3600, horizon_hours=1)
        windows = build_horizon_windows(data, "DO", step_seconds=3600, horizon_hours=1)
        self.assertEqual(row["retrospectivelyScorableOrigins"], len(windows.labels))
        self.assertLess(row["pastOnlyFeatureReadyOrigins"], 26)

    def test_optional_auxiliary_missing_is_counted_separately(self):
        data = {"DO": {i * 3600: 5.0 for i in range(50)}, "PH": {}}
        row = horizon_coverage(data, "DO", step_seconds=3600, horizon_hours=1,
                               auxiliaries=("PH",))
        self.assertEqual(row["retrospectivelyScorableOrigins"], 0)
        self.assertEqual(row["excludedMissingAuxiliaryHistory"], 26)
        self.assertEqual(row["excludedMissingTargetHistory"], 24)

    def test_paired_counts_match_actual_feature_builder_across_cadences_and_horizons(self):
        for step in (300, 3600):
            data = {
                "DO": {i * step: 5 + math.sin(i / 20) for i in range(460 if step == 3600 else 6000)},
                "PH": {i * step: 7 + math.cos(i / 20) for i in range(460 if step == 3600 else 6000)},
            }
            # Hole in auxiliary coverage must be respected by both implementations.
            del data["PH"][30 * 3600]
            for hours in (1, 3, 6, 12, 24):
                with self.subTest(step=step, hours=hours):
                    counted = horizon_coverage(data, "DO", step_seconds=step,
                                               horizon_hours=hours, auxiliaries=("PH",))
                    windows = build_horizon_windows(data, "DO", step_seconds=step,
                                                    horizon_hours=hours, auxiliaries=("PH",))
                    self.assertEqual(counted["retrospectivelyScorableOrigins"], len(windows.labels))

    def test_absent_parameter_has_null_not_fabricated_percentage(self):
        data = {"DO": {0: 5.0}}
        result = horizon_coverage(data, "SALINITY", step_seconds=3600, horizon_hours=1)
        self.assertEqual(result["observedOrigins"], 0)
        self.assertIsNone(result["pastOnlyFeatureCoveragePctOfObservedOrigins"])

    def test_invalid_feature_configuration_rejected(self):
        with self.assertRaises(ValueError):
            horizon_coverage({}, "DO", step_seconds=300, horizon_hours=1,
                             auxiliaries=("DO",))
        with self.assertRaises(ValueError):
            horizon_coverage({}, "DO", step_seconds=600, horizon_hours=1)


class ExperimentIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source, cls.target, cls.experiment = _paired()

    def test_report_is_independently_counted_and_never_operational(self):
        report = _audit(self.source, self.target, self.experiment)
        self.assertFalse(report["deploymentEligible"])
        self.assertTrue(report["researchOnly"])
        self.assertEqual(report["coverage"]["SALINITY"]["60"]["experimentStatus"],
                         "unavailable")
        for code, per_horizon in report["coverage"].items():
            for minutes, entry in per_horizon.items():
                original = self.experiment["results"][code][minutes]
                for side, original_key in (("source", "usableSourceWindows"),
                                           ("target", "usableTargetWindows")):
                    if original_key in original:
                        self.assertEqual(entry[side]["retrospectivelyScorableOrigins"],
                                         original[original_key])

    def test_source_hash_mismatch_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "source identifier or dataset SHA256 mismatch"):
            audit_experiment(self.experiment, self.source, self.target,
                             source_id="P3", target_id="P4", source_sha256="c" * 64,
                             target_sha256="b" * 64, step_seconds=3600)

    def test_target_hash_mismatch_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "target identifier or dataset SHA256 mismatch"):
            audit_experiment(self.experiment, self.source, self.target,
                             source_id="P3", target_id="P4", source_sha256="a" * 64,
                             target_sha256="c" * 64, step_seconds=3600)

    def test_changed_auxiliary_observations_cannot_silently_change_denominator(self):
        changed = copy.deepcopy(self.source)
        del changed["PH"][30 * 3600]
        with self.assertRaisesRegex(ValueError, "usableSourceWindows mismatch"):
            _audit(changed, self.target, self.experiment)

    def test_unreported_horizon_is_rejected(self):
        changed = copy.deepcopy(self.experiment)
        del changed["results"]["DO"]["60"]
        with self.assertRaisesRegex(ValueError, "Missing parameter or horizon"):
            _audit(self.source, self.target, changed)

    def test_operational_report_is_refused(self):
        changed = copy.deepcopy(self.experiment)
        changed["deploymentEligible"] = True
        with self.assertRaisesRegex(ValueError, "research-only"):
            _audit(self.source, self.target, changed)

    def test_heldout_count_beyond_available_windows_is_refused(self):
        changed = copy.deepcopy(self.experiment)
        changed["results"]["DO"]["60"]["samples"]["targetHeldout"] = 1000000
        with self.assertRaisesRegex(ValueError, "Invalid held-out"):
            _audit(self.source, self.target, changed)

    def test_status_unavailable_if_no_salinity_and_other_targets_still_audited(self):
        report = _audit(self.source, self.target, self.experiment)
        self.assertGreater(report["coverage"]["DO"]["60"]["target"]["observedOrigins"], 0)
        self.assertEqual(report["measurements"]["source"]["SALINITY"]["status"],
                         "missing_observations")


class HourlyCommandLine(unittest.TestCase):
    def test_cli_reads_existing_experiment_and_writes_read_only_audit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source_file, target_file = root / "a.csv", root / "b.csv"
            experiment_file = root / "experiment.json"
            output = root / "reports" / "coverage.json"
            for offset, file in ((0, source_file), (1, target_file)):
                with file.open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(["timestamp", "DO", "PH", "TEMPERATURE", "SALINITY"])
                    for index in range(460):
                        writer.writerow([(datetime(2024, 1, 1) + timedelta(hours=index)).isoformat(),
                                         5 + offset + index / 200, 7 + offset / 10 + index / 2000,
                                         24 + offset + index / 1000, 16 + offset + index / 300])
            from ai.forecasting.experiment import load_monteria
            from ai.forecasting.transfer_validation import _checksum
            data_a, _ = load_monteria(source_file)
            data_b, _ = load_monteria(target_file)
            with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", cheap_models):
                exp = evaluate_multi_horizon(data_a, data_b,
                                             source_id=str(source_file.resolve()),
                                             target_id=str(target_file.resolve()),
                                             step_seconds=3600, horizons=(1,))
            exp["source"]["sha256"] = _checksum(source_file)
            exp["target"]["sha256"] = _checksum(target_file)
            experiment_file.write_text(json.dumps(exp), encoding="utf-8")
            main(["--dataset", "hourly", "--source", str(source_file),
                  "--target", str(target_file), "--experiment", str(experiment_file),
                  "--output", str(output)])
            actual = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(actual["coverage"]["SALINITY"]["60"]["experimentStatus"],
                             "evaluated_not_deployed")
            self.assertFalse(actual["deploymentEligible"])
            self.assertEqual(actual["provenance"]["source"]["sha256"], _checksum(source_file))
            self.assertEqual(list(root.rglob("*.joblib")), [])
            self.assertEqual(json.loads(experiment_file.read_text(encoding="utf-8")), exp)


class KaggleCommandLine(unittest.TestCase):
    def test_cli_verifies_zip_members_and_checksums(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            archive_path = root / "ponds.zip"
            experiment_path = root / "experiment.json"
            output = root / "coverage.json"
            with zipfile.ZipFile(archive_path, "w") as archive:
                for offset, member in ((0, "IoTPond3.csv"), (1, "IoTPond4.csv")):
                    rows = ["created_at,Dissolved Oxygen(g/ml),PH,Temperature(C)"]
                    start = datetime(2024, 1, 1)
                    for index in range(3200):
                        stamp = (start + timedelta(minutes=5 * index)).isoformat()
                        rows.append(f"{stamp} CET,{5 + offset + index / 10000:.4f},"
                                    f"{7 + offset / 10 + index / 100000:.5f},"
                                    f"{24 + offset + index / 10000:.4f}")
                    archive.writestr(member, "\n".join(rows) + "\n")
            from ai.forecasting.experiment import load_kaggle
            from ai.forecasting.transfer_validation import _checksum
            left, left_audit = load_kaggle(archive_path, "IoTPond3.csv")
            right, right_audit = load_kaggle(archive_path, "IoTPond4.csv")
            with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", cheap_models):
                exp = evaluate_multi_horizon(
                    left, right, source_id="IoTPond3.csv", target_id="IoTPond4.csv",
                    step_seconds=300, horizons=(1,),
                    source_audit=left_audit, target_audit=right_audit,
                )
            exp["source"]["sha256"] = _checksum(archive_path, "IoTPond3.csv")
            exp["target"]["sha256"] = _checksum(archive_path, "IoTPond4.csv")
            experiment_path.write_text(json.dumps(exp), encoding="utf-8")
            main(["--dataset", "kaggle", "--input", str(archive_path),
                  "--experiment", str(experiment_path), "--output", str(output)])
            result = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(result["coverage"]["SALINITY"]["60"]["experimentStatus"],
                             "unavailable")
            self.assertEqual(result["provenance"]["source"]["loaderAudit"]["rawRows"], 3200)
            self.assertEqual(result["derivedFrom"]["experimentSha256"],
                             _checksum(experiment_path))
            self.assertGreater(result["coverage"]["DO"]["60"]["target"][
                "retrospectivelyScorableOrigins"], 100)
            # Keep a valid CSV but change one observed value: the digest must fail.
            with zipfile.ZipFile(archive_path, "r") as archive:
                left_bytes = archive.read("IoTPond3.csv")
                right_bytes = archive.read("IoTPond4.csv")
            right_bytes = right_bytes.replace(b",6.0000,", b",6.1000,", 1)
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("IoTPond3.csv", left_bytes)
                archive.writestr("IoTPond4.csv", right_bytes)
            with self.assertRaises(SystemExit):
                main(["--dataset", "kaggle", "--input", str(archive_path),
                      "--experiment", str(experiment_path), "--output", str(output)])

    def test_input_dataset_cannot_be_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            dataset = Path(folder) / "ponds.zip"
            dataset.write_bytes(b"keep this")
            with self.assertRaises(SystemExit):
                main(["--dataset", "kaggle", "--input", str(dataset),
                      "--experiment", str(Path(folder) / "experiment.json"),
                      "--output", str(dataset)])
            self.assertEqual(dataset.read_bytes(), b"keep this")


if __name__ == "__main__":
    unittest.main()
