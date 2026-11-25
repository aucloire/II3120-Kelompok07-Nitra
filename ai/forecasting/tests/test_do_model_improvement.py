"""Offline DO candidate selection, source-provenance and leakage contract tests."""

import csv
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import joblib
import numpy as np
from sklearn.dummy import DummyRegressor

from ai.forecasting import do_model_improvement as do


def research_source(n=320, step=3600):
    """A synthetic unit-test fixture only; not evidence of accuracy on field DO."""
    return {
        "DO": {i * step: float(6.0 + 0.005 * i + 0.5 * math.sin(i / 12)) for i in range(n)},
        "PH": {i * step: float(7.1 + 0.2 * math.sin(i / 10)) for i in range(n)},
        "TEMPERATURE": {i * step: float(29 + 0.5 * math.cos(i / 13)) for i in range(n)},
    }


class FeatureTests(unittest.TestCase):
    def test_same_6_aligned_inputs_and_next_hour_target(self):
        data = research_source(n=30)
        windows = do.build_do_windows(data, 3600)
        self.assertEqual(len(windows["y"]), 24)
        self.assertEqual(windows["do"].shape, (24, 11))
        self.assertEqual(windows["multi"].shape, (24, 23))
        self.assertEqual(windows["origins"][0], 5 * 3600)
        self.assertEqual(windows["targets"][0], 6 * 3600)
        self.assertAlmostEqual(windows["do"][0, 0], data["DO"][5 * 3600])
        self.assertAlmostEqual(windows["multi"][0, 11], data["PH"][5 * 3600])
        self.assertAlmostEqual(windows["multi"][0, 17], data["TEMPERATURE"][5 * 3600])

    def test_cadence_5m_forecasts_12_steps_in_future(self):
        windows = do.build_do_windows(research_source(n=100, step=300), 300)
        self.assertTrue(np.all(windows["targets"] - windows["origins"] == 3600))
        self.assertEqual(len(windows["y"]), 83)

    def test_missing_ph_prevents_a_fake_complete_window(self):
        data = research_source(n=30)
        del data["PH"][10 * 3600]
        windows = do.build_do_windows(data, 3600)
        self.assertEqual(len(windows["y"]), 18)
        self.assertNotIn(10 * 3600, windows["origins"])

    def test_missing_future_target_never_filled_or_interpolated(self):
        data = research_source(n=30)
        del data["DO"][20 * 3600]
        windows = do.build_do_windows(data, 3600)
        self.assertNotIn(20 * 3600, windows["targets"])
        self.assertEqual(len(windows["y"]), 17)

    def test_reject_wrong_step_or_missing_context(self):
        with self.assertRaisesRegex(ValueError, "five-minute or hourly"):
            do.build_do_windows(research_source(), 600)
        with self.assertRaisesRegex(ValueError, "DO, PH and TEMPERATURE"):
            do.build_do_windows({"DO": {}}, 3600)


class SourceScreeningTests(unittest.TestCase):
    def test_three_hour_exact_flatline_is_screened_not_declared_fraud(self):
        series = {n * 300: 5.08 for n in range(40)}
        summary = do.source_flatline_screen(series, 300)
        self.assertEqual(summary["suspectedFlatlineBuckets"], 40)
        self.assertEqual(summary["longestConstantRunMinutes"], 195)
        self.assertEqual(summary["suspectedFlatlineFraction"], 1)
        self.assertIn("not_a_confirmed_sensor_fault", summary["interpretation"])

    def test_gap_breaks_flatline_run(self):
        series = {n * 300: 5.08 for n in range(20)}
        series.update({n * 300: 5.08 for n in range(21, 41)})
        summary = do.source_flatline_screen(series, 300)
        self.assertEqual(summary["suspectedFlatlineBuckets"], 0)


class SelectionTests(unittest.TestCase):
    def test_validation_selects_candidate_only_if_at_least_5pct_better(self):
        values = {name: 1.0 for name in do.CANDIDATES}
        values["ridge_do"] = 0.949
        self.assertEqual(do.select_candidate(values), "ridge_do")
        values["ridge_do"] = 0.951
        self.assertEqual(do.select_candidate(values), "persistence")

    def test_tie_or_zero_baseline_prefers_persistence(self):
        values = {name: 0.9 for name in do.CANDIDATES}
        self.assertEqual(do.select_candidate(values), "persistence")
        values = {name: 0.1 for name in do.CANDIDATES}
        values["persistence"] = 0
        self.assertEqual(do.select_candidate(values), "persistence")

    def test_invalid_selection_metrics_rejected(self):
        data = {name: 1 for name in do.CANDIDATES}
        for score in (float("nan"), -1):
            with self.subTest(score=score):
                bad = dict(data, ridge_do=score)
                with self.assertRaises(ValueError):
                    do.select_candidate(bad)
        with self.assertRaises(ValueError):
            do.select_candidate({"persistence": 2})

    def test_trend_prediction_is_clipped_to_engineering_range(self):
        windows = {"do": np.array([[39.0, 0.0] + [0] * 9, [1.0, 30.0] + [0] * 9])}
        predicted = do.predictions_for("damped_trend", windows, np.array([0, 1]), {"step": 300})
        np.testing.assert_array_equal(predicted, np.array([40, 0]))


class HoldoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = research_source(320)
        cls.report, cls.context = do.evaluate_do(cls.source, 3600, low_do_cutoff=6.0)

    def test_split_is_chronological_and_purged(self):
        windows = do.build_do_windows(self.source, 3600)
        from ai.forecasting.experiment import purged_split
        split = purged_split(windows["origins"], windows["targets"])
        self.assertLess(windows["targets"][split["train"]][-1], windows["origins"][split["validation"]][0])
        self.assertLess(windows["targets"][split["validation"]][-1], windows["origins"][split["test"]][0])
        self.assertEqual(sum(self.report["split"].values()), sum(len(v) for v in split.values()))

    def test_report_has_no_operational_prediction_or_approval(self):
        result = self.report
        self.assertEqual(result["predictionStatus"], "unavailable")
        self.assertFalse(result["deploymentEligible"])
        self.assertFalse(result["modelSelectedForDeployment"])
        self.assertTrue(result["researchOnly"])
        self.assertEqual(result["horizonMinutes"], 60)
        self.assertEqual(result["alignedInputParameters"], ["DO", "PH", "TEMPERATURE"])
        self.assertEqual(set(result["validation"]), set(do.CANDIDATES))
        self.assertEqual(set(result["test"]), {"persistence", "selected", "exploratoryLowDO"})

    def test_non_selected_test_labels_cannot_determine_choice(self):
        # This mutates the late test period only, including test-time features.
        changed = {k: dict(v) for k, v in self.source.items()}
        # Last 25% is safely beyond validation/test boundary (80%).
        for ts in changed["DO"]:
            if ts >= 260 * 3600:
                changed["DO"][ts] += 1.3
        other, _ = do.evaluate_do(changed, 3600)
        self.assertEqual(self.report["selected"], other["selected"])
        self.assertEqual(self.report["validation"], other["validation"])
        self.assertNotEqual(self.report["test"], other["test"])

    def test_target_pond_is_evaluated_without_fitting_or_candidate_selection(self):
        target = research_source(320)
        # Different numerical scale, not a source to tune the model on.
        target["DO"] = {timestamp: value + 0.7 for timestamp, value in target["DO"].items()}
        with patch.object(do, "fit_candidates", wraps=do.fit_candidates) as fit:
            transferred, _ = do.evaluate_do(self.source, 3600, target=target)
        self.assertEqual(fit.call_count, 1)
        self.assertEqual(transferred["selected"], self.report["selected"])
        self.assertTrue(transferred["crossPondTransfer"]["noFittingOrSelectionOnTarget"])
        self.assertIn("selected", transferred["crossPondTransfer"]["test"])

    def test_optional_low_do_cutoff_and_episode_accounting(self):
        times = np.array([300, 600, 900, 1500, 1800])
        actual = np.array([3.0, 3.5, 6.0, 3.0, 4.0])
        forecast = np.array([3.0, 6.0, 6.5, 6.0, 3.0])
        q = do.low_do_diagnostics(actual, forecast, times, cutoff=4.0, step_seconds=300)
        self.assertEqual((q["tp"], q["fp"], q["fn"], q["tn"]), (1, 1, 2, 1))
        self.assertEqual(q["episodes"], 2)
        self.assertEqual(q["episodesDetected"], 1)
        self.assertIsNone(q["warningLeadTimeMinutes"])
        self.assertFalse(q["thresholdIsBiologicallyVerified"])

    def test_low_do_no_positive_examples_does_not_invent_recall(self):
        a = do.low_do_diagnostics(np.array([6.0]), np.array([6.0]), np.array([300]), cutoff=4.0, step_seconds=300)
        self.assertIsNone(a["recall"])
        self.assertIsNone(a["episodeRecall"])

    def test_invalid_cutoff_rejected(self):
        for cutoff in (-1, 0, 40, float("nan")):
            with self.subTest(cutoff=cutoff), self.assertRaises(ValueError):
                do.evaluate_do(self.source, 3600, low_do_cutoff=cutoff)


class ArtifactAndCLITests(unittest.TestCase):
    def test_only_research_model_is_exported_when_machine_learning_selected(self):
        with tempfile.TemporaryDirectory() as tmp:
            estimator = DummyRegressor(strategy="constant", constant=5)
            estimator.fit(np.ones((4, 11)), np.ones(4))
            report = {"validation": {"ridge_do": {"mae": 0.123}}}
            returned = do.export_research_candidate(Path(tmp), report,
                 {"candidate": "ridge_do", "model": estimator, "step": 3600},
                 source_sha256="e" * 64)
            self.assertEqual(returned["status"], "research_artifact_created")
            manifest = json.loads((Path(tmp) / returned["manifestFile"]).read_text())
            artifact = Path(tmp) / returned["modelFile"]
            self.assertEqual(manifest["artifactSha256"], do.sha256(artifact))
            self.assertFalse(manifest["deploymentEligible"])
            self.assertFalse(manifest["compatibleWithOperationalInference"])
            self.assertEqual(joblib.load(artifact)["status"], "research_only_not_integrated")

    def test_persistence_or_trend_does_not_export_an_ml_artifact(self):
        with tempfile.TemporaryDirectory() as tmp:
            for candidate in ("persistence", "damped_trend"):
                record = do.export_research_candidate(Path(tmp), {}, {"candidate": candidate, "step": 300},
                                                      source_sha256="a" * 64)
                self.assertEqual(record["status"], "not_exported_baseline_selected")
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_cli_writes_report_not_prediction_or_backend(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = research_source(220)
            csv_path = Path(tmp) / "normalized.csv"
            output = Path(tmp) / "report.json"
            with csv_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["timestamp", "DO", "PH", "TEMPERATURE"])
                for second in sorted(data["DO"]):
                    writer.writerow([do.time_label(second), data["DO"][second],
                                     data["PH"][second], data["TEMPERATURE"][second]])
            self.assertEqual(do.main(["--dataset", "monteria", "--input", str(csv_path), "--output", str(output)]), 0)
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(payload["predictionStatus"], "unavailable")
            self.assertFalse(payload["deploymentEligible"])
            self.assertTrue(payload["sourceSha256"])


if __name__ == "__main__":
    unittest.main()
