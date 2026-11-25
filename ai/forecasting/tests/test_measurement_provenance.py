"""Non-destructive source evidence, validation, and past-only quality signals."""

import copy
import csv
import json
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from ai.forecasting.constant_run_audit import audit_coverage_runs
from ai.forecasting.experiment import load_kaggle, load_monteria
from ai.forecasting.forecast_coverage import AUDIT_SCHEMA, measurement_audit
from ai.forecasting.measurement_provenance import (
    MeasurementEvidence, SIGNAL_CONSTANT, SIGNAL_GAP,
    build_evidence_report, main, past_only_quality_signals,
)
from ai.forecasting.transfer_validation import _checksum


class EvidenceRecords(unittest.TestCase):
    def setUp(self):
        self.fields = dict(parameter="DO", source_id="IoTPond3.csv",
                           source_sha256="a" * 64,
                           source_column="Dissolved Oxygen(g/ml)",
                           source_local_label="2021-07-28T12:45:00",
                           declared_unit_token="g/ml")

    def test_raw_field_preserves_exact_input_without_claiming_accepted_aggregate(self):
        record = MeasurementEvidence(record_kind="original_csv_field", **self.fields,
                                     raw_value_text=" 005.0800 ", source_csv_row_number=17)
        entry = record.as_dict()
        self.assertEqual(entry["rawFieldText"], " 005.0800 ")
        self.assertIsNone(entry["acceptedAggregatedValue"])
        self.assertEqual(entry["source"]["csvRowNumber"], 17)
        self.assertEqual(entry["verification"]["physicalUnit"], "unverified")
        self.assertFalse(entry["operationalForecastEligible"])
        with self.assertRaises(Exception):
            record.raw_value_text = "modified"

    def test_aggregated_cannot_fabricate_original_text_or_row(self):
        record = MeasurementEvidence(record_kind="accepted_aggregated_bucket", **self.fields,
                                     accepted_aggregated_value=5.08)
        entry = record.as_dict()
        self.assertIsNone(entry["rawFieldText"])
        self.assertIsNone(entry["source"]["csvRowNumber"])
        self.assertEqual(entry["acceptedAggregatedValue"], 5.08)
        with self.assertRaises(ValueError):
            MeasurementEvidence(record_kind="accepted_aggregated_bucket", **self.fields,
                                raw_value_text="5.08", accepted_aggregated_value=5.08)
        with self.assertRaises(ValueError):
            MeasurementEvidence(record_kind="original_csv_field", **self.fields,
                                source_csv_row_number=2, raw_value_text="5",
                                accepted_aggregated_value=5.0)

    def test_status_flags_are_not_inferred_fault_diagnoses(self):
        record = MeasurementEvidence(record_kind="accepted_aggregated_bucket", **self.fields,
                                     accepted_aggregated_value=5.08,
                                     quality_signals=(SIGNAL_CONSTANT, SIGNAL_GAP))
        item = record.as_dict()
        self.assertEqual(item["qualityStatus"], "review_recommended")
        self.assertEqual(item["verification"]["calibration"], "unverified")
        self.assertFalse(item["operationalForecastEligible"])
        with self.assertRaises(ValueError):
            MeasurementEvidence(record_kind="accepted_aggregated_bucket", **self.fields,
                                accepted_aggregated_value=1.0,
                                quality_signals=("sensor_broken",))

    def test_invalid_parameters_sha_values_row_numbers_and_quality_signals(self):
        for mutation in ({"parameter": "TDS"}, {"source_sha256": "bad"},
                         {"source_id": ""}, {"source_local_label": ""},
                         {"declared_unit_token": 99}):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                MeasurementEvidence(record_kind="accepted_aggregated_bucket",
                                    **{**self.fields, **mutation}, accepted_aggregated_value=5.0)
        for value in (True, float("nan"), float("inf"), None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                MeasurementEvidence(record_kind="accepted_aggregated_bucket", **self.fields,
                                    accepted_aggregated_value=value)
        with self.assertRaises(ValueError):
            MeasurementEvidence(record_kind="original_csv_field", **self.fields,
                                raw_value_text="5", source_csv_row_number=1)
        with self.assertRaises(ValueError):
            MeasurementEvidence(record_kind="accepted_aggregated_bucket", **self.fields,
                                accepted_aggregated_value=5,
                                quality_signals=(SIGNAL_GAP, SIGNAL_GAP))


class CausalSignals(unittest.TestCase):
    def test_constant_signal_starts_only_after_observed_threshold(self):
        source = {index * 300: 5.08 for index in range(40)}
        early = past_only_quality_signals(
            {k: v for k, v in source.items() if k <= 30 * 300},
            step_seconds=300, minimum_minutes=180)
        full = past_only_quality_signals(source, step_seconds=300, minimum_minutes=180)
        self.assertFalse(any(SIGNAL_CONSTANT in flags for flags in early.values()))
        self.assertEqual(sum(SIGNAL_CONSTANT in flags for flags in full.values()), 5)
        self.assertNotIn(SIGNAL_CONSTANT, full[34 * 300])
        self.assertIn(SIGNAL_CONSTANT, full[35 * 300])

    def test_value_change_and_gap_break_run_without_editing_data(self):
        source = {index * 300: 5.08 for index in range(40)}
        source.update({(index + 41) * 300: 5.08 for index in range(40)})
        copy_before = source.copy()
        flags = past_only_quality_signals(source, step_seconds=300, minimum_minutes=180)
        self.assertIn(SIGNAL_GAP, flags[41 * 300])
        self.assertNotIn(SIGNAL_CONSTANT, flags[41 * 300])
        self.assertEqual(sum(SIGNAL_CONSTANT in item for item in flags.values()), 10)
        self.assertEqual(source, copy_before)
        source[20 * 300] = 5.09
        flags2 = past_only_quality_signals(source, step_seconds=300, minimum_minutes=180)
        self.assertNotIn(SIGNAL_CONSTANT, flags2[35 * 300])

    def test_hourly_and_invalid_threshold(self):
        values = {hour * 3600: 5 for hour in range(5)}
        flags = past_only_quality_signals(values, step_seconds=3600, minimum_minutes=180)
        self.assertEqual(sum(SIGNAL_CONSTANT in row for row in flags.values()), 3)
        for minimum in (0, 7, True):
            with self.subTest(minimum=minimum), self.assertRaises(ValueError):
                past_only_quality_signals(values, step_seconds=300,
                                          minimum_minutes=minimum)


class ResearchCli(unittest.TestCase):
    def _paired(self, folder, *, kaggle):
        root = Path(folder)
        if kaggle:
            data_path = root / "ponds.zip"
            left = ["created_at,Dissolved Oxygen(g/ml),PH,Temperature(C)"]
            right = ["created_at,Dissolved Oxygen(g/ml),PH,Temperature(C)"]
            for n in range(45):
                local = (datetime(2024, 1, 1) + timedelta(minutes=5 * n)).isoformat() + " CET"
                left.append(f"{local},5.08000,{7.1+n/1000:.4f},23.5")
                right.append(f"{local},{6+n/1000:.4f},7.2,24.1")
            with zipfile.ZipFile(data_path, "w") as z:
                z.writestr("IoTPond3.csv", "\n".join(left) + "\n")
                z.writestr("IoTPond4.csv", "\n".join(right) + "\n")
            ids = ("IoTPond3.csv", "IoTPond4.csv")
            obs = [load_kaggle(data_path, identity) for identity in ids]
            digests = [_checksum(data_path, name) for name in ids]
            args = ["--dataset", "kaggle", "--input", str(data_path)]
            step = 300
            protected = [data_path]
        else:
            paths = (root / "p3.csv", root / "p4.csv")
            for idx, path in enumerate(paths):
                with path.open("w", encoding="utf-8", newline="") as fd:
                    writer = csv.writer(fd)
                    writer.writerow(["timestamp", "DO", "PH", "TEMPERATURE", "SALINITY"])
                    for hour in range(8):
                        timestamp = (datetime(2024, 1, 1) + timedelta(hours=hour)).isoformat()
                        writer.writerow([timestamp, 5.08 + idx, 7.1 + hour / 100,
                                         23.0 + hour / 10, 19 + idx])
            ids = tuple(str(path.resolve()) for path in paths)
            obs = [load_monteria(path) for path in paths]
            digests = [_checksum(path) for path in paths]
            args = ["--dataset", "hourly", "--source", str(paths[0]),
                    "--target", str(paths[1])]
            step = 3600
            protected = list(paths)
        data = [observation for observation, loader in obs]
        loaders = [loader for observation, loader in obs]
        coverage = {
            "schemaVersion": AUDIT_SCHEMA, "researchOnly": True,
            "deploymentEligible": False, "derivedFrom": {"historyIntervalMinutes": step // 60},
            "provenance": {
                side: {"pondId": ids[index], "sha256": digests[index],
                       "loaderAudit": loaders[index]}
                for index, side in enumerate(("source", "target"))
            },
            "measurements": {
                side: {parameter: measurement_audit(data[index].get(parameter, {}),
                                                    step_seconds=step)
                       for parameter in ("DO", "PH", "TEMPERATURE", "SALINITY")}
                for index, side in enumerate(("source", "target"))
            },
        }
        coverage_path = root / "coverage.json"
        coverage_path.write_text(json.dumps(coverage), encoding="utf-8")
        runs = audit_coverage_runs(
            coverage, data[0], data[1], source_id=ids[0], target_id=ids[1],
            source_sha256=digests[0], target_sha256=digests[1], step_seconds=step,
            source_loader_audit=loaders[0], target_loader_audit=loaders[1],
        )
        runs["provenance"]["coverageSha256"] = _checksum(coverage_path)
        runs_path = root / "runs.json"
        runs_path.write_text(json.dumps(runs), encoding="utf-8")
        return args + ["--coverage", str(coverage_path), "--run-audit", str(runs_path)], protected

    def test_hourly_csv_evidence_preserves_original_files(self):
        with tempfile.TemporaryDirectory() as folder:
            args, protected = self._paired(folder, kaggle=False)
            root = Path(folder)
            output, jsonl = root / "evidence.json", root / "buckets.jsonl"
            before = {p: p.read_bytes() for p in protected}
            main(args + ["--output", str(output), "--records-output", str(jsonl)])
            report = json.loads(output.read_text())
            self.assertEqual(report["parameters"]["source"]["SALINITY"]["acceptedBuckets"], 8)
            self.assertEqual(report["parameters"]["source"]["DO"]["pastConstantFlagged"], 6)
            lines = [json.loads(line) for line in jsonl.read_text().splitlines()]
            self.assertEqual(len(lines), 8 * 4 * 2)
            self.assertIsNone(lines[0]["rawFieldText"])
            self.assertFalse(lines[0]["operationalForecastEligible"])
            self.assertIsNone(lines[0]["declaredUnitTokenUnverified"])
            self.assertEqual({p: p.read_bytes() for p in protected}, before)

    def test_kaggle_zip_unit_tokens_and_salinity_unavailable(self):
        with tempfile.TemporaryDirectory() as folder:
            args, protected = self._paired(folder, kaggle=True)
            root = Path(folder)
            output = root / "evidence.json"
            original = protected[0].read_bytes()
            main(args + ["--output", str(output)])
            report = json.loads(output.read_text())
            self.assertEqual(report["parameters"]["source"]["DO"]["declaredUnitTokenUnverified"], "g/ml")
            self.assertEqual(report["parameters"]["target"]["TEMPERATURE"]["declaredUnitTokenUnverified"], "C")
            self.assertEqual(report["parameters"]["source"]["SALINITY"]["status"], "unavailable")
            self.assertEqual(report["parameters"]["source"]["DO"]["pastConstantFlagged"], 10)
            self.assertTrue(report["parameters"]["source"]["DO"]["examples"])
            self.assertEqual(original, protected[0].read_bytes())

    def test_reject_changed_zip_member_and_mismatched_runs(self):
        with tempfile.TemporaryDirectory() as folder:
            args, protected = self._paired(folder, kaggle=True)
            output = Path(folder) / "evidence.json"
            run_path = Path(args[args.index("--run-audit") + 1])
            original_runs = run_path.read_text()
            fake = json.loads(original_runs)
            fake["results"]["source"]["DO"]["pastOnlyFlaggedOrigins"] += 1
            run_path.write_text(json.dumps(fake))
            with self.assertRaises(SystemExit):
                main(args + ["--output", str(output)])
            self.assertFalse(output.exists())
            run_path.write_text(original_runs)
            archive = protected[0]
            with zipfile.ZipFile(archive) as z:
                left = z.read("IoTPond3.csv")
                right = z.read("IoTPond4.csv")
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("IoTPond3.csv", left.replace(b"5.08000", b"5.09000", 1))
                z.writestr("IoTPond4.csv", right)
            with self.assertRaises(SystemExit):
                main(args + ["--output", str(output)])
            self.assertFalse(output.exists())

    def test_refuse_overwrite_data_or_inputs_and_duplicate_output(self):
        with tempfile.TemporaryDirectory() as folder:
            args, protected = self._paired(folder, kaggle=False)
            out = Path(folder) / "evidence.json"
            for illegal in (str(protected[0]), args[args.index("--coverage") + 1]):
                with self.subTest(illegal=illegal), self.assertRaises(SystemExit):
                    main(args + ["--output", illegal])
            with self.assertRaises(SystemExit):
                main(args + ["--output", str(out), "--records-output", str(out)])
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
