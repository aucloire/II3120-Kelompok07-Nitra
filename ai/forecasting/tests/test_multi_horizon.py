"""Independent parameter/horizon evaluation, CLI, model-selection safety."""

import csv
import json
import math
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import numpy as np
from sklearn.dummy import DummyRegressor

from ai.forecasting.horizon_models import CANDIDATE_ORDER, choose_by_validation
from ai.forecasting.multi_horizon import (
    _parse_horizons,
    evaluate_multi_horizon,
    main,
)


def histories(count=790, salinity=True):
    source, target = {}, {}
    parameters = ["DO", "PH", "TEMPERATURE", *( ["SALINITY"] if salinity else [])]
    for index, code in enumerate(parameters):
        source[code] = {
            i * 3600: 4.5 + index * 3 + 0.02 * math.sin(i / 11) + 0.002 * i
            for i in range(count)
        }
        target[code] = {
            i * 3600: 5.5 + index * 3 + 0.015 * math.sin(i / 13) + 0.003 * i
            for i in range(count)
        }
    return source, target


def cheap_models():
    return {"ridge": DummyRegressor(strategy="mean"),
            "gradientBoosting": DummyRegressor(strategy="median"),
            "randomForest": DummyRegressor(strategy="constant", constant=5.0)}


class ModelSelectionTests(unittest.TestCase):
    def test_selects_only_when_threshold_is_cleared(self):
        values = {key: {"mae": metric} for key, metric in zip(
            CANDIDATE_ORDER, (10, 9.6, 9.5, 9.0, 9.0)
        )}
        self.assertEqual(choose_by_validation(values), "gradientBoosting")
        for name in CANDIDATE_ORDER[1:]:
            values[name]["mae"] = 9.8
        self.assertEqual(choose_by_validation(values), "persistence")

    def test_zero_baseline_and_invalid_threshold_rejected(self):
        values = {key: {"mae": index} for index, key in enumerate(CANDIDATE_ORDER)}
        self.assertEqual(choose_by_validation(values), "persistence")
        with self.assertRaises(ValueError):
            choose_by_validation(values, minimum_relative_improvement=1.0)

    def test_horizons_are_strict_and_unique(self):
        self.assertEqual(_parse_horizons("24,1,6"), (1, 6, 24))
        for raw in ("0", "2", "1,1", "", "1,no", "24,25"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                _parse_horizons(raw)


class IndependentEvaluationTests(unittest.TestCase):
    def test_four_targets_all_five_horizons_evaluated_independently(self):
        source, target = histories()
        with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", cheap_models):
            report = evaluate_multi_horizon(
                source, target, source_id="pond-A", target_id="pond-B",
                step_seconds=3600,
            )
        self.assertEqual(set(report["results"]), {"DO", "PH", "TEMPERATURE", "SALINITY"})
        self.assertEqual(report["horizonsMinutes"], [60, 180, 360, 720, 1440])
        self.assertFalse(report["deploymentEligible"])
        for by_horizon in report["results"].values():
            self.assertEqual(set(by_horizon), {"60", "180", "360", "720", "1440"})
            for row in by_horizon.values():
                self.assertEqual(row["status"], "evaluated_not_deployed")
                self.assertFalse(row["targetLabelsUsedForModelSelection"])
                self.assertEqual(set(row["targetHeldout"]), set(CANDIDATE_ORDER))
                self.assertGreaterEqual(row["samples"]["sourceValidation"], 20)
                self.assertEqual(row["selectedTargetHeldout"],
                                 row["targetHeldout"][row["selectedOnSourceValidation"]])

    def test_missing_salinity_does_not_block_other_targets(self):
        source, target = histories(salinity=False)
        with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", cheap_models):
            report = evaluate_multi_horizon(source, target, source_id="A", target_id="B",
                                            step_seconds=3600, horizons=(1, 24))
        self.assertEqual(report["results"]["SALINITY"]["60"]["status"], "unavailable")
        self.assertEqual(report["results"]["SALINITY"]["1440"]["status"], "unavailable")
        self.assertEqual(report["results"]["DO"]["1440"]["status"], "evaluated_not_deployed")

    def test_sparse_salinity_is_unavailable_without_disabling_do(self):
        source, target = histories()
        source["SALINITY"] = {ts: value for ts, value in source["SALINITY"].items()
                              if ts % (6 * 3600) == 0}
        with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", cheap_models):
            report = evaluate_multi_horizon(source, target, source_id="A", target_id="B",
                                            step_seconds=3600, horizons=(1,))
        self.assertEqual(report["results"]["SALINITY"]["60"]["status"], "unavailable")
        self.assertEqual(report["results"]["DO"]["60"]["status"], "evaluated_not_deployed")

    def test_sparse_core_auxiliary_falls_back_to_target_only(self):
        source, target = histories(salinity=False)
        source["PH"] = {stamp: value for stamp, value in source["PH"].items()
                        if stamp % (12 * 3600) == 0}
        with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", cheap_models):
            report = evaluate_multi_horizon(source, target, source_id="A", target_id="B",
                                            step_seconds=3600, horizons=(1,))
        row = report["results"]["DO"]["60"]
        self.assertEqual(row["status"], "evaluated_not_deployed")
        self.assertEqual(row["auxiliaryParameters"], [])
        self.assertIn("Optional auxiliary", row["auxiliaryFallbackReason"])
        self.assertEqual(report["results"]["PH"]["60"]["status"], "unavailable")

    def test_target_labels_do_not_change_source_selection(self):
        source, target = histories()
        altered = {code: {ts: value + 2 * math.sin(ts / 120000) for ts, value in values.items()}
                   for code, values in target.items()}
        with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", cheap_models):
            first = evaluate_multi_horizon(source, target, source_id="A", target_id="B",
                                           step_seconds=3600, horizons=(3,))
            second = evaluate_multi_horizon(source, altered, source_id="A", target_id="B",
                                            step_seconds=3600, horizons=(3,))
        for code in first["results"]:
            self.assertEqual(first["results"][code]["180"]["selectedOnSourceValidation"],
                             second["results"][code]["180"]["selectedOnSourceValidation"])

    def test_duplicate_ponds_and_invalid_horizons_rejected(self):
        source, target = histories()
        with self.assertRaises(ValueError):
            evaluate_multi_horizon(source, source, source_id="A", target_id="B",
                                   step_seconds=3600, horizons=(1,))
        with self.assertRaises(ValueError):
            evaluate_multi_horizon(source, target, source_id="A", target_id="A",
                                   step_seconds=3600, horizons=(1,))
        with self.assertRaises(ValueError):
            evaluate_multi_horizon(source, target, source_id="A", target_id="B",
                                   step_seconds=3600, horizons=(1, 1))

    def test_five_minute_twenty_four_hour_horizon_is_evaluable(self):
        count = 9000
        source = {"DO": {i * 300: 5.0 + math.sin(i / 50) for i in range(count)}}
        target = {"DO": {i * 300: 5.5 + math.sin(i / 60) for i in range(count)}}
        with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", cheap_models):
            report = evaluate_multi_horizon(source, target, source_id="P3", target_id="P4",
                                            step_seconds=300, horizons=(24,))
        row = report["results"]["DO"]["1440"]
        self.assertEqual(row["status"], "evaluated_not_deployed")
        self.assertGreater(row["samples"]["sourceValidation"], 20)

    def test_real_sklearn_candidates_fit_and_evaluate(self):
        source, target = histories(count=440, salinity=False)
        report = evaluate_multi_horizon(
            {"DO": source["DO"]}, {"DO": target["DO"]},
            source_id="A", target_id="B", step_seconds=3600, horizons=(1,),
        )
        row = report["results"]["DO"]["60"]
        self.assertEqual(row["status"], "evaluated_not_deployed")
        self.assertTrue(all(np.isfinite(row["targetHeldout"][key]["rmse"])
                            for key in CANDIDATE_ORDER))

    def test_hourly_cli_exports_json_without_models(self):
        with tempfile.TemporaryDirectory() as location:
            directory = Path(location)
            source_file = directory / "source.csv"
            target_file = directory / "target.csv"
            output = directory / "reports" / "multi.json"
            start = datetime(2024, 1, 1)
            for offset, path in ((0, source_file), (1, target_file)):
                with path.open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.writer(stream)
                    writer.writerow(["timestamp", "DO", "PH", "TEMPERATURE", "SALINITY"])
                    for i in range(460):
                        writer.writerow([(start + timedelta(hours=i)).isoformat(),
                                         5 + offset + i / 1000, 7 + offset / 10 + i / 10000,
                                         25 + offset + i / 1000, 20 + offset + i / 1000])
            with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", cheap_models):
                main(["--dataset", "hourly", "--source", str(source_file),
                      "--target", str(target_file), "--horizons", "1",
                      "--output", str(output)])
            self.assertTrue(output.is_file())
            contents = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(contents["horizonsMinutes"], [60])
            self.assertFalse(contents["deploymentEligible"])
            self.assertEqual(contents["results"]["SALINITY"]["60"]["status"],
                             "evaluated_not_deployed")
            self.assertEqual(list(directory.glob("**/*.joblib")), [])


if __name__ == "__main__":
    unittest.main()
