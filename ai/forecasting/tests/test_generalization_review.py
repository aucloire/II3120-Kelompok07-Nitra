"""Post-hoc comparison must never become held-out model selection or approval."""

import contextlib
import copy
import io
import json
import math
import tempfile
import unittest
from pathlib import Path

from ai.forecasting.generalization_review import main, review_bidirectional

FIRST_SHA = "1" * 64
SECOND_SHA = "2" * 64
CANDIDATES = ("persistence", "univariateRandomForest", "multivariateRandomForest")


def _scores(baseline: float, uni: float, multi: float) -> dict:
    return {
        name: {"mae": value, "rmse": value * 1.2}
        for name, value in zip(CANDIDATES, (baseline, uni, multi))
    }


def reports():
    base = {
        "schemaVersion": "nitra-multivariate-transfer-v1",
        "researchOnly": True,
        "deploymentEligible": False,
        "fieldValidated": False,
        "horizonMinutes": 60,
        "historyIntervalMinutes": 5,
        "featureSchema": {"baseVersion": "nitra-history6-time-v1", "historyPoints": 6},
        "selection": {
            "basedOn": "source_validation_only", "minimumRelativeMaeImprovement": .05,
        },
        "targetUse": "last_20_percent_chronological_holdout_scoring_only",
        "source": {"pondId": "Pond3", "sha256": FIRST_SHA},
        "target": {"pondId": "Pond4", "sha256": SECOND_SHA},
        "results": {},
    }
    first = copy.deepcopy(base)
    second = copy.deepcopy(base)
    second["source"], second["target"] = second["target"], second["source"]
    for code in ("DO", "PH", "TEMPERATURE"):
        baseline = 1.0
        first["results"][code] = {
            "status": "evaluated_not_deployed",
            "targetLabelsUsedForModelSelection": False,
            "comparableSamples": {"targetHeldout": 30},
            "validation": _scores(1.0, 1.1, 1.2),
            "selectedOnSourceValidation": "persistence",
            "targetHeldout": _scores(baseline, 1.4, 1.6),
            "selectedTargetHeldout": _scores(baseline, 1.4, 1.6)["persistence"],
            "shiftDiagnostics": {
                "labelDistribution": {"targetOutsideSourceTrainP10P90Fraction": .648}
            },
        }
        second["results"][code] = {
            "status": "evaluated_not_deployed",
            "targetLabelsUsedForModelSelection": False,
            "comparableSamples": {"targetHeldout": 30},
            "validation": _scores(1.0, 1.1, 1.2),
            "selectedOnSourceValidation": "persistence",
            "targetHeldout": _scores(baseline, 1.4, 1.6),
            "selectedTargetHeldout": _scores(baseline, 1.4, 1.6)["persistence"],
        }
    for report in (first, second):
        report["results"]["SALINITY"] = {
            "status": "unavailable", "sourceObservations": 0,
            "targetObservations": 0, "reason": "Missing source or target observations",
        }
    return first, second


class GeneralizationReviewTests(unittest.TestCase):
    def test_both_directions_regressions_are_diagnostic_not_deployed(self):
        report = review_bidirectional(*reports())
        self.assertTrue(report["researchOnly"])
        self.assertFalse(report["deploymentEligible"])
        self.assertEqual(report["selectionPolicy"], "unaltered_source_validation_selections_only")
        self.assertEqual(report["results"]["DO"]["candidateEvidence"]["multivariateRandomForest"]["heldoutEvidence"],
                         "no_improvement_on_either_heldout")
        self.assertAlmostEqual(report["results"]["DO"]["candidateEvidence"]["univariateRandomForest"]["forwardImprovementPercent"], -40.0)
        self.assertEqual(report["results"]["SALINITY"]["status"], "unavailable")

    def test_mixed_temperature_behavior_and_source_chosen_regression(self):
        a, b = reports()
        a["results"]["TEMPERATURE"]["targetHeldout"] = _scores(.0792, .0620, .0628)
        a["results"]["TEMPERATURE"]["selectedTargetHeldout"] = a["results"]["TEMPERATURE"]["targetHeldout"]["persistence"]
        b["results"]["TEMPERATURE"]["validation"] = _scores(1.0, .6, .7)
        b["results"]["TEMPERATURE"]["selectedOnSourceValidation"] = "univariateRandomForest"
        b["results"]["TEMPERATURE"]["targetHeldout"] = _scores(.0679, .2576, .2642)
        b["results"]["TEMPERATURE"]["selectedTargetHeldout"] = b["results"]["TEMPERATURE"]["targetHeldout"]["univariateRandomForest"]
        result = review_bidirectional(a, b)["results"]["TEMPERATURE"]
        uni = result["candidateEvidence"]["univariateRandomForest"]
        self.assertEqual(uni["heldoutEvidence"], "mixed_or_below_threshold")
        self.assertGreater(uni["forwardImprovementPercent"], 20)
        self.assertLess(uni["reverseImprovementPercent"], -270)
        self.assertEqual(result["sourceSelectedModelRegressedOnTargetIn"], ["reverse"])
        self.assertEqual(result["directions"]["reverse"]["sourceSelectedCandidate"], "univariateRandomForest")

    def test_consistent_improvement_is_not_an_approval(self):
        a, b = reports()
        for report in (a, b):
            row = report["results"]["DO"]
            row["targetHeldout"] = _scores(1., .7, .6)
            row["selectedTargetHeldout"] = row["targetHeldout"]["persistence"]
        out = review_bidirectional(a, b)
        evidence = out["results"]["DO"]["candidateEvidence"]["multivariateRandomForest"]
        self.assertEqual(evidence["heldoutEvidence"], "improves_both_heldouts")
        self.assertFalse(out["deploymentEligible"])

    def test_zero_baseline_does_not_divide_by_zero(self):
        a, b = reports()
        row = a["results"]["PH"]
        row["targetHeldout"] = _scores(0., .1, .2)
        row["selectedTargetHeldout"] = row["targetHeldout"]["persistence"]
        result = review_bidirectional(a, b)["results"]["PH"]
        self.assertEqual(result["candidateEvidence"]["univariateRandomForest"]["heldoutEvidence"],
                         "undefined_zero_persistence_mae")
        self.assertIsNone(result["candidateEvidence"]["univariateRandomForest"]["forwardImprovementPercent"])

    def test_partial_availability_is_independent(self):
        a, b = reports()
        b["results"]["PH"] = {"status": "unavailable", "reason": "Insufficient windows"}
        report = review_bidirectional(a, b)
        self.assertEqual(report["results"]["PH"]["status"], "incomplete_bidirectional_evidence")
        self.assertEqual(report["results"]["DO"]["status"], "bidirectional_diagnostic_only")

    def test_reject_mismatched_dataset_identity_or_hash(self):
        a, b = reports()
        b["target"]["sha256"] = "a" * 64
        with self.assertRaisesRegex(ValueError, "reversed directions"):
            review_bidirectional(a, b)
        a, b = reports()
        b["source"]["pondId"] = "unexpected"
        with self.assertRaisesRegex(ValueError, "reversed directions"):
            review_bidirectional(a, b)

    def test_reject_cross_schema_and_research_promotion(self):
        for key, value in (("deploymentEligible", True), ("fieldValidated", True),
                           ("researchOnly", False), ("schemaVersion", "unknown")):
            a, b = reports()
            a[key] = value
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "research-only"):
                review_bidirectional(a, b)

    def test_reject_target_label_selection_and_incorrect_source_winner(self):
        a, b = reports()
        a["results"]["DO"]["targetLabelsUsedForModelSelection"] = True
        with self.assertRaisesRegex(ValueError, "target labels"):
            review_bidirectional(a, b)
        a, b = reports()
        a["results"]["DO"]["selectedOnSourceValidation"] = "univariateRandomForest"
        a["results"]["DO"]["selectedTargetHeldout"] = a["results"]["DO"]["targetHeldout"]["univariateRandomForest"]
        with self.assertRaisesRegex(ValueError, "source validation"):
            review_bidirectional(a, b)

    def test_reject_inconsistent_selected_scores(self):
        a, b = reports()
        a["results"]["DO"]["selectedTargetHeldout"]["mae"] += .1
        with self.assertRaisesRegex(ValueError, "selected metrics"):
            review_bidirectional(a, b)

    def test_reject_bad_scores_and_incomplete_candidates(self):
        for metric in (-1, math.nan, math.inf, "2", True):
            a, b = reports()
            a["results"]["DO"]["targetHeldout"]["univariateRandomForest"]["mae"] = metric
            with self.subTest(metric=metric), self.assertRaisesRegex(ValueError, "finite, nonnegative"):
                review_bidirectional(a, b)
        a, b = reports()
        del a["results"]["DO"]["targetHeldout"]["multivariateRandomForest"]
        with self.assertRaisesRegex(ValueError, "incomplete candidate"):
            review_bidirectional(a, b)

    def test_reject_missing_pond_hash_and_model_contract_mismatch(self):
        a, b = reports()
        del a["source"]["sha256"]
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            review_bidirectional(a, b)
        a, b = reports()
        b["historyIntervalMinutes"] = 60
        with self.assertRaisesRegex(ValueError, "matching history"):
            review_bidirectional(a, b)
        a, b = reports()
        b["selection"]["minimumRelativeMaeImprovement"] = .2
        with self.assertRaisesRegex(ValueError, "matching history"):
            review_bidirectional(a, b)

    def test_cli_generates_json_and_no_operational_actions(self):
        a, b = reports()
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            forward, reverse, output = [directory / name for name in ("forward.json", "reverse.json", "result.json")]
            forward.write_text(json.dumps(a), encoding="utf-8")
            reverse.write_text(json.dumps(b), encoding="utf-8")
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                self.assertEqual(main(["--forward", str(forward), "--reverse", str(reverse),
                                       "--output", str(output)]), 0)
            document = json.loads(output.read_text(encoding="utf-8"))
            self.assertIn("SALINITY: unavailable", printed.getvalue())
            self.assertIn("RESEARCH ONLY", printed.getvalue())
            self.assertFalse(document["deploymentEligible"])
            self.assertEqual(document["results"]["DO"]["status"], "bidirectional_diagnostic_only")


if __name__ == "__main__":
    unittest.main()
