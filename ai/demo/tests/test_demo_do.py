"""Contract and integration tests for the synthetic DO demonstration model."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import numpy as np

from ai.demo.features import FEATURE_NAMES, HISTORY_POINTS, feature_vector
from ai.demo.generate_data import example_history, generate
from ai.demo.inference import ForecastUnavailable, load_model, predict, validate_history
from ai.demo.train import load_data, train, windows


class SyntheticDatasetTests(unittest.TestCase):
    def test_generation_is_reproducible_and_splits_are_disjoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.csv", Path(tmp) / "b.csv"
            generate(a)
            generate(b)
            self.assertEqual(a.read_bytes(), b.read_bytes())
            data = load_data(a)
            self.assertEqual({k: len(v) for k, v in data.items()}, {"train": 36, "validation": 12, "test": 12})
            groups = [set(map(tuple, data[k])) for k in data]
            self.assertEqual(len(set.union(*groups)), 60)
            self.assertTrue(all(len(g) == n for g, n in zip(groups, (36, 12, 12))))
            with self.assertRaises(FileExistsError):
                generate(a)

    def test_changed_data_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "data.csv"
            generate(source)
            rows = source.read_text().splitlines()
            rows[1] = rows[1].rsplit(",", 1)[0] + ",10.000"
            source.write_text("\n".join(rows) + "\n")
            with self.assertRaisesRegex(ValueError, "generator"):
                load_data(source)

    def test_missing_samples_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "data.csv"
            generate(source)
            rows = source.read_text().splitlines()
            del rows[2]
            source.write_text("\n".join(rows) + "\n")
            with self.assertRaises(ValueError):
                load_data(source)

    def test_windows_have_exact_future_target_and_no_cross_scenario_rows(self):
        a = list(range(24))
        b = [v + 10 for v in a]
        x, y, current = windows([a, b])
        self.assertEqual(x.shape, (2, len(FEATURE_NAMES)))
        np.testing.assert_array_equal(current, [11, 21])
        np.testing.assert_array_equal(y, [23, 33])
        np.testing.assert_array_equal(x[0], feature_vector(a[:12]))
        np.testing.assert_array_equal(x[1], feature_vector(b[:12]))

    def test_features_reject_bad_values(self):
        for bad in (True, "5.0", float("nan"), float("inf"), -1, 41):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                feature_vector([5.0] * (HISTORY_POINTS - 1) + [bad])


class DemoInferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        root = Path(cls.tmp.name)
        cls.source, cls.model_dir, cls.history_path = root / "data.csv", root / "model", root / "example.json"
        generate(cls.source)
        cls.manifest = train(cls.source, cls.model_dir)
        example_history(cls.history_path)
        cls.history = json.loads(cls.history_path.read_text())
        cls.now = datetime.fromisoformat(cls.history["readings"][-1]["recordedAt"])

    def forecast(self, history=None, **kwargs):
        return predict(self.history if history is None else history, self.model_dir,
                       trusted_local_artifacts=True, now=self.now, **kwargs)

    def test_model_selected_on_validation_and_evaluated_on_test(self):
        report = self.manifest["evaluation"]
        winner = report["selectedModel"]
        self.assertIn(winner, ("ridge", "random_forest"))
        self.assertLess(report["validation"][winner]["mae"], report["validation"]["persistence"]["mae"])
        self.assertLess(report["test"][winner]["mae"], report["test"]["persistence"]["mae"])
        self.assertEqual(report["windowCounts"], {"train": 9540, "validation": 3180, "test": 3180})

    def test_numeric_prediction_preserves_source_and_scope(self):
        output = self.forecast()
        self.assertTrue(0 <= output["predictedValue"] <= 40)
        self.assertEqual(output["modelVersion"], self.manifest["modelVersion"])
        self.assertEqual(output["sourceReadingId"], self.history["readings"][-1]["readingId"])
        self.assertEqual(output["sourceIdentifier"], "SIM-DO-001")
        self.assertEqual(datetime.fromisoformat(output["targetAt"]) - self.now, timedelta(hours=1))
        self.assertFalse(output["deploymentEligible"])
        self.assertFalse(output["writesPerformed"])
        self.assertEqual(output["status"], "demonstration_forecast")

    def test_offline_cli_forecast_at_latest_timestamp(self):
        result = subprocess.run([
            sys.executable, "-m", "ai.demo.inference", "--history", str(self.history_path),
            "--model-dir", str(self.model_dir), "--trusted-local-artifacts", "--as-of-latest",
        ], check=True, capture_output=True, text=True)
        output = json.loads(result.stdout)
        self.assertEqual(output["asOf"], output["inferredAt"])
        self.assertEqual(output["status"], "demonstration_forecast")
        self.assertFalse(output["writesPerformed"])

    def test_untrusted_artifact_never_loaded(self):
        with patch("ai.demo.inference.joblib.load") as loader:
            with self.assertRaises(ForecastUnavailable):
                load_model(self.model_dir)
            loader.assert_not_called()

    def test_tampered_artifact_never_loaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "manifest.json").write_bytes((self.model_dir / "manifest.json").read_bytes())
            (directory / "model.joblib").write_bytes(b"tampered")
            with patch("ai.demo.inference.joblib.load") as loader:
                with self.assertRaisesRegex(ForecastUnavailable, "checksum mismatch"):
                    load_model(directory, trusted_local_artifacts=True)
                loader.assert_not_called()

    def test_incompatible_manifest_never_loaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            manifest = copy.deepcopy(self.manifest)
            manifest["intervalMinutes"] = 60
            (directory / "manifest.json").write_text(json.dumps(manifest))
            with patch("ai.demo.inference.joblib.load") as loader:
                with self.assertRaises(ForecastUnavailable):
                    load_model(directory, trusted_local_artifacts=True)
                loader.assert_not_called()

    def test_missing_artifact_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ForecastUnavailable):
                load_model(Path(tmp), trusted_local_artifacts=True)

    def test_existing_artifacts_not_overwritten(self):
        before = (self.model_dir / "manifest.json").read_bytes()
        with self.assertRaises(ValueError):
            train(self.source, self.model_dir)
        self.assertEqual(before, (self.model_dir / "manifest.json").read_bytes())

    def test_reject_non_demo_pond(self):
        history = copy.deepcopy(self.history)
        history["pondId"] = "P001"
        with self.assertRaises(ForecastUnavailable):
            self.forecast(history)

    def test_reject_wrong_sources_parameters_units_and_invalid_measurements(self):
        for key, value in (
            ("sourceType", "iot"), ("sourceIdentifier", "SIM-OTHER"),
            ("parameterCode", "SALINITY"), ("parameterCode", "PH"),
            ("unit", "g/ml"), ("validationStatus", "invalid"), ("deviceId", "SEN-001"),
        ):
            with self.subTest(key=key, value=value):
                history = copy.deepcopy(self.history)
                history["readings"][0][key] = value
                with self.assertRaises(ForecastUnavailable):
                    self.forecast(history)

    def test_missing_provenance_rejected(self):
        history = copy.deepcopy(self.history)
        del history["readings"][0]["deviceId"]
        with self.assertRaises(ForecastUnavailable):
            self.forecast(history)

    def test_reject_insufficient_and_duplicate_history(self):
        history = copy.deepcopy(self.history)
        history["readings"].pop(0)
        with self.assertRaises(ForecastUnavailable):
            self.forecast(history)
        history = copy.deepcopy(self.history)
        history["readings"][0]["readingId"] = history["readings"][1]["readingId"]
        with self.assertRaises(ForecastUnavailable):
            self.forecast(history)

    def test_reject_five_second_replay_and_disordered_history(self):
        history = copy.deepcopy(self.history)
        for index, row in enumerate(history["readings"]):
            row["recordedAt"] = (self.now - timedelta(seconds=(11-index)*5)).isoformat()
        with self.assertRaises(ForecastUnavailable):
            self.forecast(history)
        history = copy.deepcopy(self.history)
        history["readings"].reverse()
        with self.assertRaises(ForecastUnavailable):
            self.forecast(history)

    def test_reject_cumulative_clock_drift(self):
        history = copy.deepcopy(self.history)
        for index, row in enumerate(history["readings"]):
            row["recordedAt"] = (self.now - timedelta(seconds=(11-index)*305)).isoformat()
        with self.assertRaises(ForecastUnavailable):
            self.forecast(history)

    def test_reject_stale_future_and_naive_timestamps(self):
        with self.assertRaises(ForecastUnavailable):
            validate_history(self.history, self.now + timedelta(minutes=6))
        with self.assertRaises(ForecastUnavailable):
            validate_history(self.history, self.now - timedelta(seconds=1))
        history = copy.deepcopy(self.history)
        history["readings"][0]["recordedAt"] = "2026-01-01T00:00:00"
        with self.assertRaises(ForecastUnavailable):
            self.forecast(history)

    def test_reject_bad_inference_values_before_loading(self):
        history = copy.deepcopy(self.history)
        history["readings"][-1]["value"] = float("nan")
        with patch("ai.demo.inference.load_model") as loader:
            with self.assertRaises(ForecastUnavailable):
                self.forecast(history)
            loader.assert_not_called()

    def test_model_output_outside_range_is_not_clipped(self):
        with patch("ai.demo.inference.load_model") as loader:
            loader.return_value = (type("Model", (), {"predict": lambda self, x: [100]})(), self.manifest)
            with self.assertRaises(ForecastUnavailable):
                self.forecast()


if __name__ == "__main__":
    unittest.main()
