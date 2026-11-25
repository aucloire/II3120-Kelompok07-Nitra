"""Source-only walk-forward selection and post-hoc review integrity."""

import copy
import csv
import json
import math
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import numpy as np

from ai.forecasting.horizon_features import LOOKBACK_SECONDS, build_horizon_windows
from ai.forecasting.horizon_models import CANDIDATE_ORDER
from ai.forecasting.multi_horizon import evaluate_multi_horizon, main
from ai.forecasting.multi_horizon_review import review_multi_horizon
from ai.forecasting.tests.test_multi_horizon import cheap_models, histories
from ai.forecasting.walk_forward_selection import (
    expanding_source_folds,
    select_from_walk_forward,
)


def fold_metrics(baseline=10.0, ridge=8.0, others=15.0):
    values = {name: others for name in CANDIDATE_ORDER}
    values["persistence"] = baseline
    values["ridge"] = ridge
    return {name: {"mae": value, "rmse": value * 1.25}
            for name, value in values.items()}


def paired_reports():
    source, target = histories(count=790, salinity=False)
    with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", cheap_models):
        a = evaluate_multi_horizon(source, target, source_id="P3", target_id="P4",
                                   step_seconds=3600, horizons=(1, 24),
                                   selection_method="walk_forward")
        b = evaluate_multi_horizon(target, source, source_id="P4", target_id="P3",
                                   step_seconds=3600, horizons=(1, 24),
                                   selection_method="walk_forward")
    a["source"]["sha256"], a["target"]["sha256"] = "a" * 64, "b" * 64
    b["source"]["sha256"], b["target"]["sha256"] = "b" * 64, "a" * 64
    return a, b


class FoldBoundaries(unittest.TestCase):
    def test_folds_are_expanding_and_never_see_future_labels_or_test_features(self):
        source, _ = histories(count=790)
        for hours in (1, 6, 24):
            with self.subTest(hours=hours):
                windows = build_horizon_windows(source, "DO", step_seconds=3600,
                                                horizon_hours=hours)
                folds, final_fit, source_test = expanding_source_folds(windows)
                self.assertEqual(len(folds), 3)
                self.assertTrue(np.all(np.diff(source_test) == 1))
                for i, fold in enumerate(folds):
                    train, val = fold["train"], fold["validation"]
                    self.assertGreaterEqual(len(train), 20)
                    self.assertGreaterEqual(len(val), 20)
                    self.assertLess(windows.target_times[train[-1]],
                                    windows.origins[val[0]] - LOOKBACK_SECONDS)
                    self.assertLess(windows.target_times[val[-1]],
                                    windows.origins[source_test[0]] - LOOKBACK_SECONDS)
                    if i:
                        self.assertGreater(len(train), len(folds[i - 1]["train"]))
                        self.assertLess(folds[i - 1]["validation"][-1], val[0])
                self.assertLess(windows.target_times[final_fit[-1]],
                                windows.origins[source_test[0]] - LOOKBACK_SECONDS)
                self.assertLess(final_fit[-1], source_test[0])

    def test_short_or_sparse_source_fails_closed(self):
        source, _ = histories(count=135)
        windows = build_horizon_windows(source, "DO", step_seconds=3600, horizon_hours=24)
        with self.assertRaisesRegex(ValueError, "At least 100|Insufficient"):
            expanding_source_folds(windows)

    def test_5_minute_timestamps_have_correct_24_hour_purge(self):
        data = {i * 300: 6 + 0.1 * math.sin(i / 100) for i in range(4000)}
        windows = build_horizon_windows({"DO": data}, "DO", step_seconds=300,
                                        horizon_hours=24)
        folds, final_fit, source_test = expanding_source_folds(windows)
        self.assertEqual(len(folds), 3)
        self.assertLess(windows.target_times[final_fit[-1]],
                        windows.origins[source_test[0]] - LOOKBACK_SECONDS)


class FoldSelection(unittest.TestCase):
    def test_selects_consistently_improving_ridge(self):
        metrics = [fold_metrics(10, 8), fold_metrics(10, 7), fold_metrics(10, 8)]
        selected, pooled, details = select_from_walk_forward(metrics, [20, 30, 40])
        self.assertEqual(selected, "ridge")
        self.assertEqual(details["ridge"]["positiveFolds"], 3)
        self.assertTrue(details["ridge"]["eligible"])
        self.assertAlmostEqual(pooled["ridge"]["mae"], 690 / 90)

    def test_one_large_winning_fold_cannot_hide_regression(self):
        metrics = [fold_metrics(10, 1), fold_metrics(10, 11), fold_metrics(10, 11)]
        selected, _, details = select_from_walk_forward(metrics, [20] * 3)
        self.assertEqual(selected, "persistence")
        self.assertFalse(details["ridge"]["eligible"])
        self.assertEqual(details["ridge"]["positiveFolds"], 1)

    def test_two_winning_folds_cannot_hide_severe_regression(self):
        metrics = [fold_metrics(10, 1), fold_metrics(10, 1), fold_metrics(10, 15)]
        selected, _, details = select_from_walk_forward(metrics, [20] * 3)
        self.assertEqual(selected, "persistence")
        self.assertEqual(details["ridge"]["positiveFolds"], 2)
        self.assertFalse(details["ridge"]["eligible"])

    def test_two_positive_folds_allow_minor_five_percent_regression(self):
        metrics = [fold_metrics(10, 7), fold_metrics(10, 7), fold_metrics(10, 10.5)]
        self.assertEqual(select_from_walk_forward(metrics, [20] * 3)[0], "ridge")
        metrics[2] = fold_metrics(10, 10.51)
        self.assertEqual(select_from_walk_forward(metrics, [20] * 3)[0], "persistence")

    def test_perfect_persistence_fold_prevents_promotion(self):
        metrics = [fold_metrics(10, 7), fold_metrics(0, 0), fold_metrics(10, 7)]
        selected, _, details = select_from_walk_forward(metrics, [20] * 3)
        self.assertEqual(selected, "persistence")
        self.assertIsNone(details["ridge"]["foldImprovementPercentVsPersistence"][1])

    def test_invalid_nan_scores_and_fold_sizes_fail_closed(self):
        metrics = [fold_metrics()] * 3
        for count in (19, 0, True, 20.2):
            with self.subTest(count=count), self.assertRaises(ValueError):
                select_from_walk_forward(metrics, [20, 20, count])
        bad = copy.deepcopy(metrics)
        bad[0]["ridge"]["mae"] = float("nan")
        with self.assertRaises(ValueError):
            select_from_walk_forward(bad, [20] * 3)


class Integration(unittest.TestCase):
    def test_all_targets_with_walk_forward_are_research_only(self):
        source, target = histories(count=790)
        with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", cheap_models):
            result = evaluate_multi_horizon(source, target, source_id="P3", target_id="P4",
                                            step_seconds=3600, horizons=(1, 24),
                                            selection_method="walk_forward")
        self.assertEqual(result["selection"]["method"], "walk_forward")
        self.assertFalse(result["deploymentEligible"])
        self.assertFalse(result["fieldValidated"])
        self.assertEqual(set(result["results"]), set(("DO", "PH", "TEMPERATURE", "SALINITY")))
        for parameter in result["results"]:
            for minutes in ("60", "1440"):
                row = result["results"][parameter][minutes]
                self.assertEqual(row["status"], "evaluated_not_deployed")
                self.assertFalse(row["targetLabelsUsedForModelSelection"])
                self.assertEqual(len(row["sourceWalkForward"]["folds"]), 3)
                self.assertEqual(row["selectedTargetHeldout"],
                                 row["targetHeldout"][row["selectedOnSourceValidation"]])

    def test_missing_salinity_stays_unavailable(self):
        source, target = histories(count=790, salinity=False)
        with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", cheap_models):
            result = evaluate_multi_horizon(source, target, source_id="P3", target_id="P4",
                                            step_seconds=3600, horizons=(1,),
                                            selection_method="walk_forward")
        self.assertEqual(result["results"]["SALINITY"]["60"]["status"], "unavailable")
        self.assertEqual(result["results"]["DO"]["60"]["status"], "evaluated_not_deployed")

    def test_target_value_changes_do_not_change_selection(self):
        source, target = histories(count=790, salinity=False)
        target_changed = {code: {stamp: value + 12 * math.sin(stamp / 9000)
                                 for stamp, value in history.items()}
                          for code, history in target.items()}
        with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", cheap_models):
            a = evaluate_multi_horizon(source, target, source_id="P3", target_id="P4",
                                       step_seconds=3600, horizons=(3,),
                                       selection_method="walk_forward")
            b = evaluate_multi_horizon(source, target_changed, source_id="P3", target_id="P4",
                                       step_seconds=3600, horizons=(3,),
                                       selection_method="walk_forward")
        self.assertEqual({code: a["results"][code]["180"].get("selectedOnSourceValidation")
                          for code in a["results"]},
                         {code: b["results"][code]["180"].get("selectedOnSourceValidation")
                          for code in b["results"]})

    def test_real_sklearn_fits_walk_forward_without_target_training(self):
        source, target = histories(count=550, salinity=False)
        result = evaluate_multi_horizon(
            {"DO": source["DO"]}, {"DO": target["DO"]},
            source_id="source", target_id="target", step_seconds=3600,
            horizons=(1,), selection_method="walk_forward",
        )
        row = result["results"]["DO"]["60"]
        self.assertEqual(row["status"], "evaluated_not_deployed")
        self.assertEqual(row["samples"]["sourceValidation"],
                         sum(fold["validationSamples"] for fold in row["sourceWalkForward"]["folds"]))
        self.assertTrue(all(math.isfinite(score["rmse"])
                            for score in row["targetHeldout"].values()))

    def test_short_walk_forward_history_is_reported_unavailable_not_crash(self):
        source, target = histories(count=160, salinity=False)
        with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", cheap_models):
            result = evaluate_multi_horizon({"DO": source["DO"]}, {"DO": target["DO"]},
                                            source_id="A", target_id="B", step_seconds=3600,
                                            horizons=(24,), selection_method="walk_forward")
        self.assertEqual(result["results"]["DO"]["1440"]["status"], "unavailable")
        self.assertIn("Insufficient", result["results"]["DO"]["1440"]["reason"])

    def test_hourly_cli_exposes_walk_forward_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for index, name in enumerate(("pondA.csv", "pondB.csv")):
                with (root / name).open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(("timestamp", "DO", "PH", "TEMPERATURE"))
                    for i in range(470):
                        writer.writerow(((datetime(2024, 1, 1) + timedelta(hours=i)).isoformat(),
                                         5 + index + i / 1000, 7 + index / 10 + i / 10000,
                                         22 + index + i / 100))
            output = root / "reports" / "walk.json"
            with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", cheap_models):
                main(["--dataset", "hourly", "--source", str(root / "pondA.csv"),
                      "--target", str(root / "pondB.csv"), "--horizons", "1",
                      "--selection-method", "walk-forward", "--output", str(output)])
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(report["selection"]["method"], "walk_forward")
            self.assertEqual(len(report["results"]["DO"]["60"]["sourceWalkForward"]["folds"]), 3)
            self.assertEqual(report["results"]["SALINITY"]["60"]["status"], "unavailable")
            self.assertFalse(report["deploymentEligible"])

    def test_posthoc_review_accepts_consistent_walk_forward_reports(self):
        a, b = paired_reports()
        result = review_multi_horizon(a, b)
        self.assertEqual(result["summary"]["evaluatedParameterHorizons"], 6)
        self.assertFalse(result["deploymentEligible"])

    def test_posthoc_review_rejects_false_fold_selection_or_metrics(self):
        a, b = paired_reports()
        row = a["results"]["DO"]["60"]
        row["selectedOnSourceValidation"] = "ridge"
        row["selectedTargetHeldout"] = row["targetHeldout"]["ridge"]
        with self.assertRaisesRegex(ValueError, "source validation"):
            review_multi_horizon(a, b)
        a, b = paired_reports()
        a["results"]["DO"]["60"]["sourceWalkForward"]["folds"][0]["candidateScores"]["ridge"]["mae"] = 0.0
        with self.assertRaisesRegex(ValueError, "inconsistent walk-forward"):
            review_multi_horizon(a, b)

    def test_posthoc_review_rejects_missing_or_leaky_fold_audit(self):
        a, b = paired_reports()
        del a["results"]["DO"]["60"]["sourceWalkForward"]
        with self.assertRaises(ValueError):
            review_multi_horizon(a, b)
        a, b = paired_reports()
        fold = a["results"]["DO"]["60"]["sourceWalkForward"]["folds"][0]
        fold["lastTrainTargetTime"] = fold["firstValidationFeatureTime"]
        with self.assertRaisesRegex(ValueError, "overlapping"):
            review_multi_horizon(a, b)

    def test_cannot_compare_different_selection_methods_as_same_protocol(self):
        a, b = paired_reports()
        b["selection"]["method"] = "single_split"
        with self.assertRaisesRegex(ValueError, "matching source-selection"):
            review_multi_horizon(a, b)


if __name__ == "__main__":
    unittest.main()
