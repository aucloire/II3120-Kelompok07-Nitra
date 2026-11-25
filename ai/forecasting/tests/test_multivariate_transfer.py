"""Research-only multivariate transfer regression and leakage guards."""

import csv
import json
import math
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import numpy as np

from ai.forecasting.multivariate_transfer import (
    aligned_windows,
    choose_on_source,
    evaluate_multivariate_transfer,
    main,
)


class FastRegressor:
    """Lightweight estimator for deterministic split/contract tests only."""

    def __init__(self, **kwargs):
        self.training_examples = None

    def fit(self, x, y):
        self.training_examples = len(y)
        self.train_mean = float(np.mean(y))
        return self

    def predict(self, x):
        return np.full(len(x), self.train_mean)


def pond(n=240, *, offset=0, include_salinity=True):
    source = {"DO": {}, "PH": {}, "TEMPERATURE": {}}
    if include_salinity:
        source["SALINITY"] = {}
    for i in range(n):
        stamp = i * 3600
        source["DO"][stamp] = 5.0 + offset + math.sin(i / 4) * 0.25
        source["PH"][stamp] = 7.1 + offset / 10 + math.cos(i / 8) * 0.2
        source["TEMPERATURE"][stamp] = 27.0 + offset + math.sin(i / 12) * 1.4
        if include_salinity:
            source["SALINITY"][stamp] = 21.0 + offset + math.sin(i / 14)
    return source


def score(mae):
    return {"mae": mae, "rmse": mae}


class FeatureContractTests(unittest.TestCase):
    def test_aligned_features_only_use_history_and_future_label_is_separate(self):
        data = pond(140)
        codes = ("DO", "PH", "TEMPERATURE", "SALINITY")
        result = aligned_windows(data, "DO", codes, 3600)
        self.assertEqual(result["featureColumns"], 11 + 3 * 6)
        self.assertTrue(np.all(result["targets"] - result["origins"] == 3600))
        origin = int(result["origins"][7])
        position = 7
        self.assertAlmostEqual(result["multivariate"][position, 11], data["PH"][origin])
        self.assertAlmostEqual(result["multivariate"][position, 12], data["PH"][origin - 3600])
        self.assertAlmostEqual(result["labels"][position], data["DO"][origin + 3600])
        baseline = result["multivariate"][position].copy()
        # A future sensor value or label may not affect the current feature vector.
        data["PH"][origin + 3600] = 1.0
        data["DO"][origin + 3600] = 1.0
        changed = aligned_windows(data, "DO", codes, 3600)
        np.testing.assert_array_equal(baseline, changed["multivariate"][position])
        self.assertNotEqual(changed["labels"][position], result["labels"][position])

    def test_missing_auxiliary_lag_excludes_window_without_imputation(self):
        data = pond(140)
        complete = aligned_windows(data, "DO", ("DO", "PH", "TEMPERATURE"), 3600)
        del data["PH"][14 * 3600]
        partial = aligned_windows(data, "DO", ("DO", "PH", "TEMPERATURE"), 3600)
        self.assertEqual(len(complete["labels"]) - len(partial["labels"]), 6)
        self.assertFalse(set(range(14, 20)) & set(partial["origins"] // 3600))

    def test_invalid_feature_codes_and_interval_rejected(self):
        data = pond(140)
        for code, codes, interval in [
            ("PH", ("DO",), 3600),
            ("DO", ("DO", "DO"), 3600),
            ("DO", ("DO", "UNKNOWN"), 3600),
            ("DO", ("DO", "PH"), 600),
        ]:
            with self.subTest(codes=codes, interval=interval), self.assertRaises(ValueError):
                aligned_windows(data, code, codes, interval)


class SelectionTests(unittest.TestCase):
    def test_minimum_gain_and_ties_prefer_simpler_candidate(self):
        val = {"persistence": score(1), "univariateRandomForest": score(0.95),
               "multivariateRandomForest": score(0.95)}
        self.assertEqual(choose_on_source(val), "univariateRandomForest")
        val["multivariateRandomForest"] = score(0.94)
        self.assertEqual(choose_on_source(val), "multivariateRandomForest")
        val["univariateRandomForest"] = score(0.98)
        val["multivariateRandomForest"] = score(0.951)
        self.assertEqual(choose_on_source(val), "persistence")
        val["persistence"] = score(0)
        self.assertEqual(choose_on_source(val), "persistence")

    def test_target_labels_cannot_change_source_selection(self):
        source, target = pond(offset=0), pond(offset=1)
        with patch("ai.forecasting.multivariate_transfer.RandomForestRegressor", FastRegressor):
            first = evaluate_multivariate_transfer(source, target, source_id="P1", target_id="P2", step_seconds=3600)
            for key in target:
                target[key] = {t: v + (t // 3600) * 0.05 for t, v in target[key].items()}
            second = evaluate_multivariate_transfer(source, target, source_id="P1", target_id="P2", step_seconds=3600)
        for code in source:
            a, b = first["results"][code], second["results"][code]
            self.assertEqual(a["validation"], b["validation"])
            self.assertEqual(a["selectedOnSourceValidation"], b["selectedOnSourceValidation"])
            self.assertNotEqual(a["selectedTargetHeldout"], b["selectedTargetHeldout"])
            self.assertFalse(a["targetLabelsUsedForModelSelection"])


class EvaluationTests(unittest.TestCase):
    def test_all_four_targets_can_be_compared_on_matched_windows(self):
        with patch("ai.forecasting.multivariate_transfer.RandomForestRegressor", FastRegressor):
            result = evaluate_multivariate_transfer(
                pond(offset=0), pond(offset=2), source_id="pond-a", target_id="pond-b", step_seconds=3600
            )
        self.assertFalse(result["deploymentEligible"])
        self.assertEqual(len(result["sharedHistoricalParameters"]), 4)
        for code, row in result["results"].items():
            self.assertEqual(row["status"], "evaluated_not_deployed", code)
            self.assertEqual(row["featureColumns"], 29)
            self.assertEqual(set(row["targetHeldout"]), {
                "persistence", "univariateRandomForest", "multivariateRandomForest"
            })
            self.assertGreater(row["comparableSamples"]["targetHeldout"], 20)

    def test_real_random_forest_fits_and_scores_matched_windows(self):
        # Exercise scikit-learn itself, not only the deterministic test double.
        result = evaluate_multivariate_transfer(
            pond(n=180, include_salinity=False),
            pond(n=180, include_salinity=False, offset=1),
            source_id="pond-a", target_id="pond-b", step_seconds=3600,
        )
        for code in ("DO", "PH", "TEMPERATURE"):
            row = result["results"][code]
            self.assertEqual(row["status"], "evaluated_not_deployed")
            for candidate in ("persistence", "univariateRandomForest", "multivariateRandomForest"):
                self.assertTrue(math.isfinite(row["targetHeldout"][candidate]["mae"]))
                self.assertTrue(math.isfinite(row["validation"][candidate]["rmse"]))

    def test_missing_salinity_does_not_disable_other_targets(self):
        with patch("ai.forecasting.multivariate_transfer.RandomForestRegressor", FastRegressor):
            result = evaluate_multivariate_transfer(
                pond(include_salinity=False), pond(include_salinity=False, offset=2),
                source_id="pond-a", target_id="pond-b", step_seconds=3600,
            )
        self.assertEqual(result["results"]["SALINITY"]["status"], "unavailable")
        for code in ("DO", "PH", "TEMPERATURE"):
            self.assertEqual(result["results"][code]["status"], "evaluated_not_deployed")
            self.assertEqual(result["results"][code]["featureColumns"], 23)

    def test_strongly_duplicated_pond_history_is_rejected(self):
        data = pond()
        with self.assertRaisesRegex(ValueError, "duplicated"):
            evaluate_multivariate_transfer(data, data, source_id="a", target_id="b", step_seconds=3600)

    def test_sparse_auxiliary_data_produces_unavailable_not_imputed(self):
        a, b = pond(), pond(offset=1)
        a["PH"] = {t: value for t, value in a["PH"].items() if t % (7 * 3600) == 0}
        result = evaluate_multivariate_transfer(a, b, source_id="a", target_id="b", step_seconds=3600)
        self.assertEqual(result["results"]["DO"]["status"], "unavailable")
        self.assertIn("100 usable", result["results"]["DO"]["reason"])
        self.assertFalse(result["deploymentEligible"])

    def test_kaggle_cli_uses_shared_past_features_without_salinity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "ponds.zip"
            start = datetime(2021, 6, 19)
            with zipfile.ZipFile(archive, "w") as handle:
                for member, shift in (("IoTPond3.csv", 0), ("IoTPond4.csv", 1)):
                    rows = ["created_at,Dissolved Oxygen(g/ml),PH,Temperature(C)"]
                    for i in range(380):
                        stamp = (start + timedelta(minutes=5 * i, seconds=1)).strftime("%Y-%m-%d %H:%M:%S CET")
                        rows.append(f"{stamp},{5 + shift + math.sin(i / 8)},{7 + 0.1 * shift},{27 + shift + math.cos(i / 15)}")
                    handle.writestr(member, "\n".join(rows) + "\n")
            outfile = root / "kaggle.json"
            with patch("ai.forecasting.multivariate_transfer.RandomForestRegressor", FastRegressor):
                self.assertEqual(main(["--dataset", "kaggle", "--input", str(archive),
                                       "--output", str(outfile)]), 0)
            report = json.loads(outfile.read_text(encoding="utf-8"))
            self.assertEqual(report["historyIntervalMinutes"], 5)
            self.assertEqual(report["results"]["SALINITY"]["status"], "unavailable")
            self.assertEqual(report["results"]["DO"]["status"], "evaluated_not_deployed")

    def test_cli_writes_research_json_with_explicit_absent_salinity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_path, target_path = root / "one.csv", root / "two.csv"
            for path, shift in ((source_path, 0), (target_path, 1)):
                with path.open("w", encoding="utf-8", newline="") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(("timestamp", "DO", "PH", "TEMPERATURE"))
                    start = datetime(2024, 1, 1)
                    for i in range(240):
                        writer.writerow((start + timedelta(hours=i), 6 + shift + math.sin(i / 8),
                                         7 + shift / 10 + math.cos(i / 9), 27 + shift + math.cos(i / 12)))
            outfile = root / "research" / "report.json"
            with patch("ai.forecasting.multivariate_transfer.RandomForestRegressor", FastRegressor):
                self.assertEqual(main(["--dataset", "hourly", "--source", str(source_path),
                                       "--target", str(target_path), "--output", str(outfile)]), 0)
            result = json.loads(outfile.read_text(encoding="utf-8"))
            self.assertFalse(result["deploymentEligible"])
            self.assertEqual(result["results"]["SALINITY"]["status"], "unavailable")
            self.assertIsNotNone(result["source"]["sha256"])


if __name__ == "__main__":
    unittest.main()
