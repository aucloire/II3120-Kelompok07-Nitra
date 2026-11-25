"""Offline DO preprocessing ablation: causality, comparable test rows, safe selection."""

import math
import unittest
from unittest.mock import patch

import numpy as np
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ai.forecasting import do_preprocessing_ablation as experiment


def source(count=750, step=300, *, start=1_700_006_400):
    stamps = [start + i * step for i in range(count)]
    return {
        "DO": {ts: 6.5 + 0.2 * math.sin(i / 13) + i * 0.0005
               for i, ts in enumerate(stamps)},
        "PH": {ts: 7.2 + 0.1 * math.cos(i / 18)
               for i, ts in enumerate(stamps)},
        "TEMPERATURE": {ts: 28.0 + 0.1 * math.sin(i / 24)
                        for i, ts in enumerate(stamps)},
    }


class CompletedAggregationTests(unittest.TestCase):
    def test_median_only_uses_completed_past_buckets(self):
        original = {p: {300: 1, 600: 8, 900: 3, 1200: 20}
                    for p in experiment.PARAMETERS}
        result = experiment.aggregate_completed_buckets(original, input_step=300, bins=3)
        self.assertEqual(result["DO"], {900: 3.0})
        original["DO"][1200] = 99
        self.assertEqual(experiment.aggregate_completed_buckets(
            original, input_step=300, bins=3)["DO"][900], 3.0)

    def test_missing_component_buckets_are_not_filled(self):
        original = {p: {300: 1, 600: 8, 900: 3, 1200: 4, 1500: 5, 1800: 6}
                    for p in experiment.PARAMETERS}
        del original["DO"][1500]
        result = experiment.aggregate_completed_buckets(original, input_step=300, bins=3)
        self.assertNotIn(1800, result["DO"])
        self.assertIn(1800, result["PH"])

    def test_wrong_aggregation_parameters_blocked(self):
        with self.assertRaises(ValueError):
            experiment.aggregate_completed_buckets(source(), input_step=60, bins=3)
        with self.assertRaises(ValueError):
            experiment.aggregate_completed_buckets(source(), input_step=300, bins=4)


class CausalWindowTests(unittest.TestCase):
    def test_future_label_change_does_not_change_features(self):
        original = source()
        windows = experiment.build_ablation_windows(original, 300)
        origin = int(windows["origins"][20])
        label_stamp = origin + 3600
        edited = source()
        edited["DO"][label_stamp] += 5
        changed = experiment.build_ablation_windows(edited, 300)
        index = 20
        for field in ("recent", "median", "context"):
            np.testing.assert_array_equal(windows[field][index], changed[field][index])
        self.assertNotEqual(windows["y"][index], changed["y"][index])

    def test_labels_remain_original_not_median_smoothed(self):
        original = source()
        target = list(original["DO"])[100]
        original["DO"][target] += 3
        windows = experiment.build_ablation_windows(original, 300)
        i = np.where(windows["targets"] == target)[0][0]
        self.assertEqual(windows["y"][i], original["DO"][target])
        self.assertTrue(np.all(np.isfinite(windows["context"])))

    def test_no_gap_interpolation_and_shared_candidate_samples(self):
        original = source()
        size = len(experiment.build_ablation_windows(original, 300)["y"])
        del original["PH"][list(original["PH"])[120]]
        windows = experiment.build_ablation_windows(original, 300)
        self.assertLess(len(windows["y"]), size)
        self.assertEqual(len(windows["y"]), len(windows["recent"]))
        self.assertEqual(len(windows["y"]), len(windows["median"]))
        self.assertEqual(len(windows["y"]), len(windows["context"]))

    def test_flatline_flag_uses_only_past_data(self):
        original = source()
        timestamps = list(original["DO"])
        for t in timestamps[70:115]:
            original["DO"][t] = 5.08
        flags = experiment._constant_runs(original["DO"], 300)
        self.assertEqual(flags[timestamps[70]], 1)
        self.assertEqual(flags[timestamps[107]], 38)
        self.assertEqual(flags[timestamps[115]], 1)
        w = experiment.build_ablation_windows(original, 300)
        idx = np.where(w["origins"] == timestamps[107])[0][0]
        self.assertTrue(w["inputFlatlineFlag"][idx])

    def test_purged_splits_do_not_share_feature_and_label_interval(self):
        w = experiment.build_ablation_windows(source(), 300)
        parts = experiment._split(w, 300)
        self.assertLess(w["targets"][parts["train"][-1]],
                        w["origins"][parts["validation"][0]] - 24 * 300)
        self.assertLess(w["targets"][parts["validation"][-1]],
                        w["origins"][parts["test"][0]] - 24 * 300)


class RobustValidationTests(unittest.TestCase):
    def test_requires_improvement_across_both_validation_regimes(self):
        general = {name: {"mae": 2.0} for name in experiment.CANDIDATES}
        general["persistence"] = {"mae": 1.0}
        general["ridge_recent"] = {"mae": 0.7}
        early = {name: dict(record) for name, record in general.items()}
        late = {name: dict(record) for name, record in general.items()}
        self.assertEqual(experiment._select(general, [early, late]), "ridge_recent")
        late["ridge_recent"] = {"mae": 1.01}
        self.assertEqual(experiment._select(general, [early, late]), "persistence")

    def test_report_remains_research_only(self):
        simple_models = {
            name: make_pipeline(StandardScaler(), Ridge(alpha=10.0))
            for name in experiment.CANDIDATES if name != "persistence"
        }
        with patch.object(experiment, "_models", return_value=simple_models):
            report = experiment.evaluate(source(), 300)
        self.assertFalse(report["deploymentEligible"])
        self.assertTrue(report["researchOnly"])
        self.assertFalse(report["targetDOLabelSmoothed"])
        self.assertFalse(report["gapFillingPerformed"])
        self.assertEqual(report["predictionStatus"], "unavailable")
        self.assertEqual(len(report["validationChronologicalHalves"]), 2)
        self.assertIn(report["selectedByValidationOnly"], experiment.CANDIDATES)
        self.assertGreater(report["heldoutTest"]["samples"], 20)


if __name__ == "__main__":
    unittest.main()
