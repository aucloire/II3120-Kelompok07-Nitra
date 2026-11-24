"""Guards for validation-only DO warning research, including scarce-event behavior."""

import csv
import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.dummy import DummyRegressor

from ai.forecasting.early_warning_research import (
    analyze_do_risk,
    budget_cutoff,
    chronological_validation_halves,
    event_episode_scores,
    f2_score,
)
from ai.forecasting.experiment import build_windows, load_monteria, purged_split
from ai.forecasting.features import FEATURE_COUNT, FEATURE_SCHEMA_VERSION
from ai.forecasting.inference import InferenceUnavailable


class RiskResearchHelpersTests(unittest.TestCase):
    def test_calibration_and_assessment_are_purged_and_disjoint(self):
        origins = np.arange(200) * 3600
        targets = origins + 3600
        calibration, assessment = chronological_validation_halves(
            np.arange(50, 150), origins, targets
        )
        self.assertLess(targets[calibration[-1]], origins[assessment[0]])
        self.assertEqual(len(set(calibration) & set(assessment)), 0)
        self.assertTrue(np.all(np.diff(assessment) > 0))

    def test_budget_is_not_exceeded_even_with_ties(self):
        for scores in [np.linspace(0.0, 0.9, 10), np.ones(10), np.array([0.0] * 9 + [1.0])]:
            cutoff = budget_cutoff(scores, 0.20)
            self.assertLessEqual(int(np.count_nonzero(scores > cutoff)), 2)

    def test_budget_rejects_bad_inputs(self):
        for rate in [-0.1, 0.0, 0.75, float("nan")]:
            with self.subTest(rate=rate), self.assertRaises(ValueError):
                budget_cutoff(np.arange(10), rate)
        with self.assertRaises(ValueError):
            budget_cutoff(np.array([0.1, float("inf")]), 0.5)

    def test_f2_favors_recall_but_counts_false_alarms(self):
        self.assertAlmostEqual(
            f2_score({"truePositive": 1, "falsePositive": 1, "falseNegative": 2}),
            5 / 14,
        )
        self.assertIsNone(f2_score({"truePositive": 0, "falsePositive": 0, "falseNegative": 0}))

    def test_event_episode_metrics_and_false_positive_runs(self):
        truth = np.array([1, 1, 0, 1, 1, 0, 1], dtype=bool)
        predicted = np.array([1, 0, 1, 0, 1, 0, 0], dtype=bool)
        result = event_episode_scores(truth, predicted, np.arange(7) * 3600)
        self.assertEqual(result["observedEpisodes"], 3)
        self.assertEqual(result["episodesWithAnyDetectedTarget"], 2)
        self.assertEqual(result["episodeOnsetsDetected"], 1)
        self.assertEqual(result["falsePositiveTargetHours"], 1)
        self.assertEqual(result["falsePositiveRuns"], 1)

    def test_timestamp_gap_breaks_episode(self):
        result = event_episode_scores(
            np.array([True, True]), np.array([False, False]), np.array([3600, 10800])
        )
        self.assertEqual(result["observedEpisodes"], 2)
        with self.assertRaises(ValueError):
            event_episode_scores(np.array([True, True]), np.array([False, False]), np.array([3600, 3600]))


class RiskResearchIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.csv_path = root / "hourly.csv"
        self.model_dir = root / "models"
        self.model_dir.mkdir()
        self._write_csv()
        self._create_manifest()

    def _write_csv(self, end_do: float | None = None, start_override: int = 320):
        start = datetime(2024, 1, 1)
        with self.csv_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["timestamp", "DO", "PH", "TEMPERATURE"])
            for i in range(360):
                # Ensures both classes are represented in train and early validation.
                value = 5.7 if i % 4 == 0 else 6.5
                if i >= start_override and end_do is not None:
                    value = end_do
                writer.writerow([(start + timedelta(hours=i)).isoformat(), value, 7.5, 27.0])

    def _create_manifest(self):
        version = "monteria-do-rf60-test-research-v1"
        artifact = self.model_dir / f"{version}.joblib"
        model = DummyRegressor(strategy="constant", constant=6.5)
        model.fit(np.ones((5, FEATURE_COUNT)), np.ones(5))
        joblib.dump(
            {"model": model, "parameterCode": "DO", "modelVersion": version,
             "featureSchemaVersion": FEATURE_SCHEMA_VERSION, "status": "research_only"},
            artifact,
        )
        hash_csv = hashlib.sha256(self.csv_path.read_bytes()).hexdigest()
        values, _ = load_monteria(self.csv_path)
        _, _, origins, targets = build_windows(values["DO"], 3600)
        split = purged_split(origins, targets)
        entry = {
            "status": "research_selected", "deploymentEligible": False,
            "modelVersion": version, "parameterCode": "DO", "artifactFile": artifact.name,
            "artifactSha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
            "featureSchemaVersion": FEATURE_SCHEMA_VERSION,
            "featureCount": FEATURE_COUNT, "historyPoints": 6, "historyIntervalMinutes": 60,
            "horizonMinutes": 60,
            "sourceTimestampSemantics": "local_unspecified_no_verified_utc_offset",
            "scikitLearnVersion": sklearn.__version__,
            "sourceSha256": hash_csv,
            "samples": {name: len(idx) for name, idx in split.items()},
        }
        manifest = {
            "deploymentStatus": "research_only_not_integrated", "sourceSha256": hash_csv,
            "models": {"DO": entry},
        }
        (self.model_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def test_assessment_is_validation_only(self):
        report, rows = analyze_do_risk(self.csv_path, self.model_dir, 6.0)
        self.assertEqual(report["status"], "exploratory_validation_only")
        self.assertFalse(report["deploymentEligible"])
        self.assertLess(report["counts"]["assessment"]["samples"], 80)
        self.assertEqual(len(rows), report["counts"]["assessment"]["samples"])
        self.assertLessEqual(
            report["modelSelection"]["candidateCalibrationResults"][
                report["modelSelection"]["selectedClassifier"]
            ]["confusion"]["alertFraction"],
            0.10,
        )
        self.assertEqual(len(report["lateValidationAssessment"]), 3)
        self.assertTrue(all(row["targetSourceLocal"] > row["originSourceLocal"] for row in rows))

    def test_insufficient_positive_events_never_fit_classifier(self):
        report, details = analyze_do_risk(self.csv_path, self.model_dir, 4.0)
        self.assertEqual(report["status"], "insufficient_warning_examples")
        self.assertEqual(details, [])
        self.assertNotIn("modelSelection", report)
        self.assertNotIn("lateValidationAssessment", report)

    def test_prior_test_labels_are_not_used_for_assessment_or_selection(self):
        original, original_details = analyze_do_risk(self.csv_path, self.model_dir, 6.0)
        self._write_csv(end_do=4.5)
        self._create_manifest()
        changed, changed_details = analyze_do_risk(self.csv_path, self.model_dir, 6.0)
        self.assertEqual(original["modelSelection"], changed["modelSelection"])
        self.assertEqual(original["lateValidationAssessment"], changed["lateValidationAssessment"])
        self.assertEqual(original_details, changed_details)

    def test_late_validation_labels_do_not_change_selection(self):
        original, _ = analyze_do_risk(self.csv_path, self.model_dir, 6.0)
        # Hour 280 falls in late validation; its labels must never influence calibration.
        self._write_csv(end_do=4.5, start_override=280)
        self._create_manifest()
        changed, _ = analyze_do_risk(self.csv_path, self.model_dir, 6.0)
        self.assertEqual(original["modelSelection"], changed["modelSelection"])
        self.assertNotEqual(original["lateValidationAssessment"], changed["lateValidationAssessment"])

    def test_source_checksum_change_is_rejected(self):
        self.csv_path.write_text(self.csv_path.read_text() + "\n", encoding="utf-8")
        with self.assertRaisesRegex(InferenceUnavailable, "checksum"):
            analyze_do_risk(self.csv_path, self.model_dir, 6.0)

    def test_invalid_budget_is_rejected(self):
        with self.assertRaises(ValueError):
            analyze_do_risk(self.csv_path, self.model_dir, 6.0, max_alert_rate=0)


if __name__ == "__main__":
    unittest.main()
