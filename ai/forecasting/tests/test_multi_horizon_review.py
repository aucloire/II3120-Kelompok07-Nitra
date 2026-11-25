"""Integrity, independence, and reproducibility checks for post-hoc reviews."""

import contextlib
import copy
import io
import json
import math
import tempfile
import unittest
from pathlib import Path

from ai.forecasting.horizon_models import CANDIDATE_ORDER
from ai.forecasting.multi_horizon import SCHEMA_VERSION as SOURCE_SCHEMA
from ai.forecasting.multi_horizon_review import main, review_multi_horizon


HORIZONS = (60, 180, 360, 720, 1440)
PARAMETERS = ("DO", "PH", "TEMPERATURE", "SALINITY")


def metrics(mae):
    return {"mae": mae, "rmse": mae * 1.2}


def _row(selected, persistence_mae, selected_mae=None):
    validation_mae = {name: 1.1 for name in CANDIDATE_ORDER}
    validation_mae["persistence"] = 1.0
    if selected != "persistence":
        validation_mae[selected] = .70
    target_mae = {name: 2 * persistence_mae for name in CANDIDATE_ORDER}
    target_mae["persistence"] = persistence_mae
    if selected != "persistence":
        target_mae[selected] = selected_mae
    # The non-selected Ridge candidate is better than persistence in the forward
    # temperature case, but model-selection still relies on source validation.
    source_validation = {name: metrics(mae) for name, mae in validation_mae.items()}
    target = {name: metrics(mae) for name, mae in target_mae.items()}
    gains = {name: 100 * (persistence_mae - score["mae"]) / persistence_mae
             if persistence_mae > 0 else None for name, score in target.items()}
    return {
        "status": "evaluated_not_deployed",
        "samples": {"sourceTrain": 100, "sourceValidation": 40,
                    "sourceTest": 25, "targetHeldout": 80},
        "sourceValidation": source_validation,
        "selectedOnSourceValidation": selected,
        "targetHeldout": target,
        "selectedTargetHeldout": copy.deepcopy(target[selected]),
        "targetRelativeMaeImprovementPercentVsPersistence": gains,
        "targetLabelsUsedForModelSelection": False,
    }


def reports():
    def report(source_id, target_id, source_hash, target_hash):
        return {
            "schemaVersion": SOURCE_SCHEMA,
            "researchOnly": True,
            "deploymentEligible": False,
            "fieldValidated": False,
            "source": {"pondId": source_id, "sha256": source_hash},
            "target": {"pondId": target_id, "sha256": target_hash},
            "horizonsMinutes": list(HORIZONS),
            "historyIntervalMinutes": 5,
            "historyContextHours": 24,
            "featureSchemaVersion": "historical-features-v1",
            "sourceSplit": "65% train / 15% validation / 20% test, with feature-and-horizon purge",
            "targetUse": "final_20_percent_scoring_only",
            "selection": {
                "basedOn": "source_validation_only",
                "minimumRelativeMaeImprovement": .05,
                "candidatePreferenceOnTie": list(CANDIDATE_ORDER),
                "candidateModels": {"ridge": "Ridge(alpha=10)", "gradientBoosting": "fixed GB",
                                    "randomForest": "fixed RF"},
            },
            "results": {
                code: {str(minutes): _row("persistence", 1.0) for minutes in HORIZONS}
                for code in PARAMETERS
            },
        }
    a = report("IoTPond3.csv", "IoTPond4.csv", "a" * 64, "b" * 64)
    b = report("IoTPond4.csv", "IoTPond3.csv", "b" * 64, "a" * 64)
    for report in (a, b):
        for minutes in HORIZONS:
            report["results"]["SALINITY"][str(minutes)] = {
                "status": "unavailable", "reason": "Missing source or target observations"}
    # Reproduce the main behavior in the user's results.
    a["results"]["TEMPERATURE"]["60"] = _row("ridge", .0678699284, .0420252750)
    b["results"]["TEMPERATURE"]["60"] = _row("gradientBoosting", .0634, .3225)
    a["results"]["DO"]["720"] = _row("persistence", 2.1401)
    b["results"]["DO"]["720"] = _row("ridge", .0971, 1.5707)
    b["results"]["PH"]["360"] = _row("ridge", .1285, .1092)
    return a, b


class MultiHorizonReviewTests(unittest.TestCase):
    def test_temperature_flags_one_direction_regression(self):
        a, b = reports()
        result = review_multi_horizon(a, b)
        temp = result["results"]["TEMPERATURE"]["60"]
        self.assertEqual(temp["sourceSelectedModelRegressedOnTargetIn"], ["reverse"])
        self.assertEqual(temp["sourceSelectedMaeAtLeastDoubleBaselineIn"], ["reverse"])
        self.assertAlmostEqual(temp["directions"]["forward"]["selectedTargetImprovementPercentVsPersistence"],
                               38.08, places=1)
        self.assertLess(temp["directions"]["reverse"]["selectedTargetImprovementPercentVsPersistence"], -400)
        self.assertFalse(result["deploymentEligible"])
        self.assertFalse(result["fieldValidated"])
        self.assertFalse(result["targetLabelsUsedForModelSelection"])

    def test_do_reverse_12_hour_failure_not_promoted(self):
        a, b = reports()
        result = review_multi_horizon(a, b)["results"]["DO"]["720"]
        self.assertEqual(result["directions"]["reverse"]["sourceSelectedCandidate"], "ridge")
        self.assertLess(result["directions"]["reverse"]["selectedTargetImprovementPercentVsPersistence"], -1500)
        self.assertEqual(result["sourceSelectedModelRegressedOnTargetIn"], ["reverse"])
        self.assertEqual(result["candidateEvidence"]["ridge"]["heldoutEvidence"],
                         "no_improvement_on_either_heldout")

    def test_unavailable_salinity_remains_independent(self):
        a, b = reports()
        result = review_multi_horizon(a, b)
        self.assertEqual(result["results"]["SALINITY"]["1440"]["status"], "unavailable")
        self.assertEqual(result["results"]["TEMPERATURE"]["60"]["status"],
                         "bidirectional_diagnostic_only")

    def test_one_direction_missing_is_not_claimed_bidirectional(self):
        a, b = reports()
        b["results"]["PH"]["180"] = {"status": "unavailable", "reason": "Insufficient history"}
        row = review_multi_horizon(a, b)["results"]["PH"]["180"]
        self.assertEqual(row["status"], "incomplete_bidirectional_evidence")
        self.assertIsNone(row["candidateEvidence"])

    def test_consistent_post_hoc_improvement_is_never_approval(self):
        a, b = reports()
        for report in (a, b):
            row = report["results"]["PH"]["60"]
            baseline = row["targetHeldout"]["persistence"]["mae"]
            row["targetHeldout"]["randomForest"] = metrics(.7 * baseline)
            row["targetRelativeMaeImprovementPercentVsPersistence"]["randomForest"] = 30.0
        result = review_multi_horizon(a, b)
        evidence = result["results"]["PH"]["60"]["candidateEvidence"]["randomForest"]
        self.assertEqual(evidence["heldoutEvidence"], "improves_both_heldouts")
        self.assertEqual(result["summary"]["candidateImprovesBothDirections"],
                         [{"parameter": "PH", "horizonMinutes": 60, "candidate": "randomForest"}])
        self.assertFalse(result["deploymentEligible"])
        self.assertEqual(result["results"]["PH"]["60"]["directions"]["forward"]["sourceSelectedCandidate"],
                         "persistence")

    def test_zero_persistence_baseline_not_divided_by_zero(self):
        a, b = reports()
        a["results"]["DO"]["60"] = _row("persistence", 0.0)
        result = review_multi_horizon(a, b)["results"]["DO"]["60"]
        self.assertIsNone(result["directions"]["forward"]["selectedTargetImprovementPercentVsPersistence"])
        self.assertEqual(result["candidateEvidence"]["ridge"]["heldoutEvidence"],
                         "undefined_zero_baseline")

    def test_reject_mismatched_reverse_dataset_or_hash(self):
        a, b = reports()
        b["source"]["sha256"] = "c" * 64
        with self.assertRaisesRegex(ValueError, "reversed directions"):
            review_multi_horizon(a, b)
        a, b = reports()
        b["target"]["pondId"] = "different.csv"
        with self.assertRaisesRegex(ValueError, "reversed directions"):
            review_multi_horizon(a, b)

    def test_reject_unmatched_horizons_and_missing_entries(self):
        a, b = reports()
        b["horizonsMinutes"] = [60, 180]
        b["results"] = {code: {str(k): entry for k, entry in values.items()
                               if k in ("60", "180")}
                        for code, values in b["results"].items()}
        with self.assertRaisesRegex(ValueError, "matching forecast horizons"):
            review_multi_horizon(a, b)
        a, b = reports()
        del b["results"]["DO"]["360"]
        with self.assertRaisesRegex(ValueError, "all requested horizons"):
            review_multi_horizon(a, b)

    def test_reject_incompatible_feature_and_selection_contracts(self):
        for key in ("featureSchemaVersion", "historyIntervalMinutes", "targetUse", "sourceSplit"):
            a, b = reports()
            b[key] = "different"
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "matching|incompatible held-out"):
                review_multi_horizon(a, b)
        a, b = reports()
        b["selection"]["candidateModels"]["ridge"] = "different alpha"
        with self.assertRaisesRegex(ValueError, "matching source-selection"):
            review_multi_horizon(a, b)

    def test_reject_false_research_safety_status(self):
        for key, value in (("schemaVersion", "invalid"), ("researchOnly", False),
                           ("deploymentEligible", True), ("fieldValidated", True)):
            a, b = reports()
            a[key] = value
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "research report"):
                review_multi_horizon(a, b)

    def test_reject_selection_using_target_labels(self):
        a, b = reports()
        b["results"]["DO"]["60"]["targetLabelsUsedForModelSelection"] = True
        with self.assertRaisesRegex(ValueError, "target labels"):
            review_multi_horizon(a, b)

    def test_reject_incorrect_source_validation_selection(self):
        a, b = reports()
        row = a["results"]["DO"]["60"]
        row["selectedOnSourceValidation"] = "ridge"
        row["selectedTargetHeldout"] = row["targetHeldout"]["ridge"]
        with self.assertRaisesRegex(ValueError, "source validation"):
            review_multi_horizon(a, b)

    def test_reject_corrupt_target_scores_and_missing_candidate(self):
        for bad in (math.nan, math.inf, -1, True, "3"):
            a, b = reports()
            a["results"]["DO"]["60"]["targetHeldout"]["ridge"]["mae"] = bad
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "finite nonnegative"):
                review_multi_horizon(a, b)
        a, b = reports()
        del a["results"]["DO"]["60"]["targetHeldout"]["ridge"]
        with self.assertRaisesRegex(ValueError, "all five candidates"):
            review_multi_horizon(a, b)

    def test_reject_selected_score_or_baseline_disagreement(self):
        a, b = reports()
        a["results"]["TEMPERATURE"]["60"]["selectedTargetHeldout"]["mae"] = 8.0
        with self.assertRaisesRegex(ValueError, "contradict"):
            review_multi_horizon(a, b)
        a, b = reports()
        a["results"]["TEMPERATURE"]["60"]["targetRelativeMaeImprovementPercentVsPersistence"]["ridge"] = 200
        with self.assertRaisesRegex(ValueError, "inconsistent baseline"):
            review_multi_horizon(a, b)

    def test_zero_baseline_cli_prints_valid_report(self):
        a, b = reports()
        a["results"]["DO"]["60"] = _row("persistence", 0.0)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            forward, reverse, output = [root / f for f in ("forward.json", "reverse.json", "review.json")]
            forward.write_text(json.dumps(a), encoding="utf-8")
            reverse.write_text(json.dumps(b), encoding="utf-8")
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                self.assertEqual(main(["--forward", str(forward), "--reverse", str(reverse),
                                       "--output", str(output)]), 0)
            review = json.loads(output.read_text(encoding="utf-8"))
            self.assertIn("undefined (zero baseline MAE)", stream.getvalue())
            self.assertIn("RESEARCH ONLY", stream.getvalue())
            self.assertEqual(review["schemaVersion"], "nitra-multi-horizon-review-v1")
            self.assertFalse(review["deploymentEligible"])
            self.assertEqual(set(review["results"]), set(PARAMETERS))
            self.assertEqual(len(review["results"]["TEMPERATURE"]), len(HORIZONS))


if __name__ == "__main__":
    unittest.main()
