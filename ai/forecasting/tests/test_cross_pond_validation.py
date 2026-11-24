"""Offline, source-scale cross-pond diagnostics and data-quality guards."""

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np

from ai.forecasting.cross_pond_validation import (
    _json_numpy_scalar,
    episode_metrics,
    flatline_summary,
    identical_triplets,
    selected_regressor,
    transfer_regression,
)
from ai.forecasting.experiment import build_windows, load_kaggle, purged_split


class KaggleQualityChecks(unittest.TestCase):
    def test_drop_date_only_growth_rows_without_inventing_time(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr(
                    "IoTPond4.csv",
                    "created_at,Dissolved Oxygen(g/ml),PH,Temperature(C),Fish_Weight(g)\n"
                    "2021-06-19 00:00:04 CET,3.1,7.1,25,\n"
                    "9/10/2021,,,,336.1\n",
                )
            data, audit = load_kaggle(path, "IoTPond4.csv")
            self.assertEqual(audit["rawRows"], 2)
            self.assertEqual(audit["excludedDateOnlyGrowthRows"], 1)
            self.assertEqual(len(data["DO"]), 1)

    def test_reject_date_only_rows_with_real_measurements(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr(
                    "IoTPond4.csv",
                    "created_at,Dissolved Oxygen(g/ml),PH,Temperature(C)\n"
                    "9/10/2021,4.0,7,25\n",
                )
            with self.assertRaisesRegex(ValueError, "Date-only"):
                load_kaggle(path, "IoTPond4.csv")

    def test_flatline_counter_never_crosses_a_gap(self):
        data = {300 * i: 5.08 for i in range(38)}
        data.update({300 * (i + 40): 5.08 for i in range(35)})
        result = flatline_summary(data)
        self.assertEqual(result["flatlineBuckets"], 38)
        self.assertEqual(result["longestRunBuckets"], 38)
        self.assertAlmostEqual(result["fraction"], 38 / 73)
        self.assertEqual(flatline_summary({})["fraction"], None)

    def test_duplicate_triples_checked_only_at_shared_timestamps(self):
        source = {p: {300: 1, 600: 2} for p in ("DO", "PH", "TEMPERATURE")}
        target = {p: {300: 1, 900: 2} for p in ("DO", "PH", "TEMPERATURE")}
        report = identical_triplets(source, target)
        self.assertEqual(report["sharedFiveMinuteTimestamps"], 1)
        self.assertEqual(report["identicalThreeParameterVectors"], 1)


class CrossPondProtocolTests(unittest.TestCase):
    def test_episodes_use_five_minute_gaps_not_hourly_spacing(self):
        truth = np.array([True, True, True, True, False, True], dtype=bool)
        flags = np.array([True, False, False, False, True, False], dtype=bool)
        seconds = np.array([0, 300, 900, 1200, 1500, 1800])
        stats = episode_metrics(truth, flags, seconds)
        self.assertEqual(stats["episodes"], 3)
        self.assertEqual(stats["episodesDetected"], 1)
        self.assertEqual(stats["falsePositiveRuns"], 1)
        self.assertEqual(stats["onsetsDetected"], 1)

    def test_invalid_episode_order_fails(self):
        with self.assertRaisesRegex(ValueError, "increase"):
            episode_metrics(np.array([True, True]), np.array([False, False]), np.array([5, 5]))

    def test_json_numpy_numeric_scalars_serialize(self):
        output = json.loads(json.dumps({"count": np.int64(47), "mae": np.float64(0.5)},
                                       default=_json_numpy_scalar))
        self.assertEqual(output, {"count": 47, "mae": 0.5})

    def test_source_validation_determines_choice_and_ties(self):
        self.assertEqual(selected_regressor(0.20, 0.15), "randomForest")
        self.assertEqual(selected_regressor(0.20, 0.20), "persistence")
        self.assertEqual(selected_regressor(0.20, 0.30), "persistence")

    def test_target_holdout_labels_cannot_change_model_choice(self):
        timeline = {i * 300: (5 + np.sin(i / 20)) for i in range(350)}
        x, y, origin, target_time = build_windows(timeline, 300)
        split = purged_split(origin, target_time)
        source = {"windows": {"DO": {
            "x": x, "y": y, "origin": origin, "target": target_time, "split": split
        }}}
        first = {"windows": {"DO": {
            "x": x.copy(), "y": y.copy(), "origin": origin, "target": target_time, "split": split
        }}}
        second = {"windows": {"DO": {
            "x": x.copy(), "y": y.copy(), "origin": origin, "target": target_time, "split": split
        }}}
        second["windows"]["DO"]["y"][split["test"]] = 1000
        result1, _ = transfer_regression(source, first, "DO")
        result2, _ = transfer_regression(source, second, "DO")
        self.assertEqual(result1["selectedOnSourceValidation"], result2["selectedOnSourceValidation"])
        self.assertEqual(result1["sourceValidation"], result2["sourceValidation"])
        self.assertNotEqual(result1["targetHeldout"], result2["targetHeldout"])


if __name__ == "__main__":
    unittest.main()
