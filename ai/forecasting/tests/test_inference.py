"""Research inference safety and feature parity tests, no production deployment."""

import csv
import hashlib
import json
import math
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.dummy import DummyRegressor

from ai.forecasting.experiment import build_windows
from ai.forecasting.export_research import export_models
from ai.forecasting.features import FEATURE_COUNT, FEATURE_SCHEMA_VERSION, feature_vector
from ai.forecasting.inference import (
    InferenceUnavailable,
    load_research_model,
    predict_research,
)


class FeatureParityTests(unittest.TestCase):
    def test_training_and_inference_use_the_same_feature_order(self):
        # Every feature including time-of-day must match exactly.
        values = {i * 3600: 5 + math.sin(i) for i in range(100)}
        x, _, origins, _ = build_windows(values, 3600)
        origin = int(origins[0])
        history = [values[origin - i * 3600] for i in range(6)]
        observed = feature_vector(history, datetime(1970, 1, 1) + timedelta(seconds=origin))
        np.testing.assert_array_equal(x[0], observed)
        self.assertEqual(x.shape[1], FEATURE_COUNT)


class ResearchExportTests(unittest.TestCase):
    def test_export_creates_auditable_manifest_from_hourly_source(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "hourly.csv"
            target = Path(directory) / "models"
            start = datetime(2024, 1, 1)
            with source.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["timestamp", "DO", "PH", "TEMPERATURE"])
                for i in range(280):
                    cycle = math.sin(2 * math.pi * i / 24)
                    writer.writerow(
                        [(start + timedelta(hours=i)).isoformat(),
                         6 + cycle, 7 + cycle / 2, 28 + cycle]
                    )
            report = export_models(source, target)
            self.assertEqual(report["horizonMinutes"], 60)
            self.assertEqual(report["deploymentStatus"], "research_only_not_integrated")
            self.assertEqual(report["salinity"]["status"], "unavailable")
            self.assertTrue((target / "manifest.json").is_file())
            for entry in report["models"].values():
                self.assertFalse(entry["deploymentEligible"])
                self.assertGreater(entry["samples"]["test"], 20)
                self.assertEqual(sum(p["samples"] for p in entry["testByChronologicalThird"]),
                                 entry["samples"]["test"])


class ResearchInferenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        version = "monteria-do-rf60-research-v1"
        artifact = self.directory / f"{version}.joblib"
        model = DummyRegressor(strategy="constant", constant=5.5)
        model.fit(np.ones((4, FEATURE_COUNT)), np.ones(4))
        joblib.dump(
            {
                "model": model,
                "status": "research_only",
                "parameterCode": "DO",
                "modelVersion": version,
                "featureSchemaVersion": FEATURE_SCHEMA_VERSION,
            },
            artifact,
        )
        manifest = {
            "deploymentStatus": "research_only_not_integrated",
            "models": {
                "DO": {
                    "status": "research_selected",
                    "deploymentEligible": False,
                    "modelVersion": version,
                    "parameterCode": "DO",
                    "artifactFile": artifact.name,
                    "artifactSha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
                    "featureSchemaVersion": FEATURE_SCHEMA_VERSION,
                    "featureCount": FEATURE_COUNT,
                    "historyPoints": 6,
                    "historyIntervalMinutes": 60,
                    "horizonMinutes": 60,
                    "sourceTimestampSemantics": "local_unspecified_no_verified_utc_offset",
                    "scikitLearnVersion": sklearn.__version__,
                }
            },
        }
        (self.directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        self.origin = datetime(2024, 5, 24, 20, 0)
        self.history = [
            {
                "timestamp": (self.origin - timedelta(hours=i)).isoformat(),
                "value": 5.4,
            }
            for i in reversed(range(6))
        ]

    def forecast(self, history=None, now=None, parameter="DO"):
        return predict_research(
            self.directory,
            parameter,
            self.history if history is None else history,
            self.origin.isoformat() if now is None else now,
        )

    def test_valid_research_prediction_with_version_and_horizon(self):
        result = self.forecast()
        self.assertAlmostEqual(result["predictedValueSourceScale"], 5.5)
        self.assertEqual(result["horizonMinutes"], 60)
        self.assertEqual(result["targetAtSourceLocal"], "2024-05-24T21:00:00")
        self.assertTrue(result["researchOnly"])
        self.assertFalse(result["deploymentEligible"])

    def test_missing_or_out_of_order_history_is_rejected(self):
        with self.assertRaises(InferenceUnavailable):
            self.forecast(self.history[:-1])
        gaps = [dict(item) for item in self.history]
        gaps[-2]["timestamp"] = gaps[-3]["timestamp"]
        with self.assertRaises(InferenceUnavailable):
            self.forecast(gaps)

    def test_stale_and_future_inputs_are_rejected(self):
        with self.assertRaises(InferenceUnavailable):
            self.forecast(now=(self.origin + timedelta(minutes=61)).isoformat())
        with self.assertRaises(InferenceUnavailable):
            self.forecast(now=(self.origin - timedelta(minutes=1)).isoformat())

    def test_invalid_and_wrong_unit_compatible_types_are_rejected(self):
        bad = [dict(item) for item in self.history]
        bad[-1]["value"] = "5.4"
        with self.assertRaises(InferenceUnavailable):
            self.forecast(bad)
        bad[-1]["value"] = 99.0
        with self.assertRaises(InferenceUnavailable):
            self.forecast(bad)
        bad[-1]["value"] = float("nan")
        with self.assertRaises(InferenceUnavailable):
            self.forecast(bad)

    def test_source_clock_must_be_naive_until_timezone_verified(self):
        bad = [dict(item) for item in self.history]
        bad[-1]["timestamp"] += "+07:00"
        with self.assertRaises(InferenceUnavailable):
            self.forecast(bad)
        with self.assertRaises(InferenceUnavailable):
            self.forecast(now=self.origin.isoformat() + "+07:00")

    def test_salinity_is_unavailable(self):
        with self.assertRaises(InferenceUnavailable):
            self.forecast(parameter="SALINITY")

    def test_wrong_sklearn_version_is_rejected(self):
        path = self.directory / "manifest.json"
        manifest = json.loads(path.read_text())
        manifest["models"]["DO"]["scikitLearnVersion"] = "0.0"
        path.write_text(json.dumps(manifest))
        with self.assertRaises(InferenceUnavailable):
            load_research_model(self.directory, "DO")

    def test_modified_artifact_is_blocked_before_joblib_load(self):
        model_entry = json.loads((self.directory / "manifest.json").read_text())["models"]["DO"]
        artifact = self.directory / model_entry["artifactFile"]
        artifact.write_bytes(artifact.read_bytes() + b"extra")
        with self.assertRaisesRegex(InferenceUnavailable, "checksum mismatch"):
            load_research_model(self.directory, "DO")

    def test_research_only_flag_cannot_be_silently_promoted(self):
        path = self.directory / "manifest.json"
        manifest = json.loads(path.read_text())
        manifest["models"]["DO"]["deploymentEligible"] = True
        path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(InferenceUnavailable, "nonresearch"):
            load_research_model(self.directory, "DO")


if __name__ == "__main__":
    unittest.main()
