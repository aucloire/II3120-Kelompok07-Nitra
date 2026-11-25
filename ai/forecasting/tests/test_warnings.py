"""Threshold-aware forecast evaluation tests."""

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

from ai.forecasting.experiment import build_windows, load_monteria, purged_split
from ai.forecasting.evaluate_warnings import (
    classification_scores,
    evaluate,
    validate_bounds,
    warning_mask,
)
from ai.forecasting.features import FEATURE_COUNT, FEATURE_SCHEMA_VERSION
from ai.forecasting.inference import InferenceUnavailable


class WarningClassificationTests(unittest.TestCase):
    def test_strict_boundary_equality_is_not_warning(self):
        actual = np.array([4.0, 3.99, 8.01, 8.0])
        self.assertEqual(
            warning_mask(actual, 4.0, 8.0).tolist(), [False, True, True, False]
        )

    def test_confusion_matrix_and_rates(self):
        actual = np.array([True, True, False, False, False])
        predicted = np.array([True, False, True, False, False])
        row = classification_scores(actual, predicted)
        self.assertEqual((row["truePositive"], row["falsePositive"], row["falseNegative"], row["trueNegative"]), (1, 1, 1, 2))
        self.assertAlmostEqual(row["precision"], 0.5)
        self.assertAlmostEqual(row["recall"], 0.5)
        self.assertAlmostEqual(row["specificity"], 2/3)
        self.assertAlmostEqual(row["falsePositiveRate"], 1/3)
        self.assertAlmostEqual(row["falseNegativeRate"], 0.5)

    def test_no_actual_warning_means_undefined_recall(self):
        result = classification_scores(np.array([False, False]), np.array([False, False]))
        self.assertEqual(result["actualWarnings"], 0)
        self.assertIsNone(result["precision"])
        self.assertIsNone(result["recall"])
        self.assertIsNone(result["f1"])
        self.assertIsNone(result["falseNegativeRate"])
        self.assertEqual(result["falsePositiveRate"], 0)

    def test_no_predicted_warning_means_undefined_precision_not_perfect(self):
        result = classification_scores(np.array([True, False]), np.array([False, False]))
        self.assertIsNone(result["precision"])
        self.assertEqual(result["f1"], 0.0)
        self.assertEqual(result["recall"], 0)
        self.assertEqual(result["falseNegative"], 1)

    def test_zero_samples_are_undefined(self):
        result = classification_scores(np.array([], dtype=bool), np.array([], dtype=bool))
        self.assertEqual(result["samples"], 0)
        self.assertIsNone(result["recall"])
        self.assertIsNone(result["specificity"])

    def test_invalid_thresholds_rejected(self):
        invalid_cases = [
            ("DO", None, None),
            ("DO", math.nan, None),
            ("DO", -2, None),
            ("PH", 9, 7),
            ("SALINITY", None, 71),
            ("TURBIDITY", None, 30),
        ]
        for args in invalid_cases:
            with self.subTest(args=args), self.assertRaises(ValueError):
                validate_bounds(*args)

    def test_valid_salinity_thresholds_accepted(self):
        validate_bounds("SALINITY", None, 30)
        validate_bounds("SALINITY", 20, 40)

    def test_unaligned_arrays_rejected(self):
        with self.assertRaises(ValueError):
            classification_scores(np.array([True, False]), np.array([True]))


class WarningResearchIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.input = root / "hourly.csv"
        self.models = root / "models"
        self.models.mkdir()
        start = datetime(2024, 1, 1)
        with self.input.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["timestamp", "DO", "PH", "TEMPERATURE"])
            for i in range(250):
                writer.writerow([(start + timedelta(hours=i)).isoformat(), 6.0 + i / 1000, 7.0, 27.0])
        version = "monteria-do-rf60-test-research-v1"
        artifact = self.models / f"{version}.joblib"
        model = DummyRegressor(strategy="constant", constant=6.0)
        model.fit(np.ones((4, FEATURE_COUNT)), np.ones(4))
        joblib.dump({"model": model, "parameterCode": "DO", "modelVersion": version,
                     "featureSchemaVersion": FEATURE_SCHEMA_VERSION, "status": "research_only"}, artifact)
        sha = hashlib.sha256(self.input.read_bytes()).hexdigest()
        observations, _ = load_monteria(self.input)
        _, _, o, t = build_windows(observations["DO"], 3600)
        split = purged_split(o, t)
        entry = {
            "status": "research_selected", "deploymentEligible": False,
            "modelVersion": version, "parameterCode": "DO", "artifactFile": artifact.name,
            "artifactSha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
            "featureSchemaVersion": FEATURE_SCHEMA_VERSION,
            "featureCount": FEATURE_COUNT, "historyPoints": 6, "historyIntervalMinutes": 60,
            "horizonMinutes": 60,
            "sourceTimestampSemantics": "local_unspecified_no_verified_utc_offset",
            "scikitLearnVersion": sklearn.__version__,
            "sourceSha256": sha,
            "samples": {name: len(inds) for name, inds in split.items()},
        }
        manifest = {"deploymentStatus": "research_only_not_integrated", "sourceSha256": sha,
                    "models": {"DO": entry}}
        (self.models / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        self.test_count = len(split["test"])

    def test_evaluation_uses_exact_held_out_test_samples(self):
        report, detail = evaluate(self.input, self.models, "DO", minimum=6.2, maximum=None)
        self.assertEqual(len(detail), self.test_count)
        self.assertEqual(report["testSamples"], self.test_count)
        self.assertEqual(report["coverage"]["pairedFraction"], 1)
        self.assertEqual(report["warningClassification"]["randomForest"]["samples"], self.test_count)
        self.assertTrue(report["researchOnly"])
        self.assertFalse(report["deploymentEligible"])
        self.assertTrue(all(row["targetSourceLocal"] > row["originSourceLocal"] for row in detail))

    def test_out_of_range_model_outputs_report_unavailable_not_safe(self):
        path = self.models / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        entry = manifest["models"]["DO"]
        artifact = self.models / entry["artifactFile"]
        bad_model = DummyRegressor(strategy="constant", constant=100.0)
        bad_model.fit(np.ones((4, FEATURE_COUNT)), np.ones(4))
        joblib.dump(
            {"model": bad_model, "parameterCode": "DO", "modelVersion": entry["modelVersion"],
             "featureSchemaVersion": FEATURE_SCHEMA_VERSION, "status": "research_only"},
            artifact,
        )
        entry["artifactSha256"] = hashlib.sha256(artifact.read_bytes()).hexdigest()
        path.write_text(json.dumps(manifest), encoding="utf-8")
        report, rows = evaluate(self.input, self.models, "DO", minimum=6.5, maximum=None)
        self.assertEqual(report["coverage"]["pairedEvaluatedSamples"], 0)
        self.assertEqual(report["coverage"]["invalidForestPredictions"], self.test_count)
        self.assertEqual(report["coverage"]["actualWarningsWithoutPairedPrediction"], self.test_count)
        self.assertIsNone(report["warningClassification"]["randomForest"]["recall"])
        self.assertTrue(all(row["randomForestWarning"] == "" for row in rows))

    def test_rejects_different_source_csv(self):
        self.input.write_text(self.input.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        with self.assertRaisesRegex(InferenceUnavailable, "checksum"):
            evaluate(self.input, self.models, "DO", minimum=6.0, maximum=None)

    def test_rejects_missing_model(self):
        with self.assertRaises(InferenceUnavailable):
            evaluate(self.input, self.models, "PH", minimum=6.5, maximum=8.5)


if __name__ == "__main__":
    unittest.main()
