"""Post-selection change diagnostics: source-only cutoff and no live gating."""

import contextlib
import io
import math
import unittest
from unittest.mock import patch

import numpy as np

from ai.forecasting.multivariate_transfer import evaluate_multivariate_transfer
from ai.forecasting.shift_diagnostics import source_target_shift_audit
from ai.forecasting.tests.test_multivariate_transfer import FastRegressor, pond
from ai.forecasting.transfer_diagnostics import main as print_report


class SourceDefinedCutoffTests(unittest.TestCase):
    def test_heldout_jump_groups_and_absolute_error_share(self):
        source_y = np.arange(10.0)
        source_latest = np.zeros(10)
        target_y = np.array([2., 5., 12., 15.])
        target_latest = np.array([0., 4., 1., 2.])
        predictions = np.array([0., 4., 2., 3.])
        row = source_target_shift_audit(source_y, source_latest, target_y, target_latest, predictions)
        audit = row["oneHourAbsoluteChange"]
        self.assertAlmostEqual(audit["cutoff"], 8.1)
        self.assertEqual(audit["status"], "assessed_not_deployed")
        self.assertAlmostEqual(audit["targetHeldoutAboveCutoffFraction"], .5)
        self.assertEqual(audit["aboveCutoff"]["samples"], 2)
        self.assertAlmostEqual(audit["aboveCutoff"]["selectedMae"], 11.)
        self.assertAlmostEqual(audit["atOrBelowCutoff"]["selectedMae"], 1.5)
        self.assertAlmostEqual(audit["selectedAbsoluteErrorShareAboveCutoff"], 22 / 25)
        self.assertEqual(row["sourceReference"], "source_train_labels_and_latest_only")

    def test_source_cutoff_does_not_depend_on_target_labels_or_predictions(self):
        source_y = np.arange(20., dtype=float)
        zero = np.zeros(20)
        first = source_target_shift_audit(source_y, zero, [1., 2.], [0., 0.], [0., 0.])
        second = source_target_shift_audit(source_y, zero, [999., 1000.], [0., 0.], [900., 900.])
        assert_key = "oneHourAbsoluteChange"
        self.assertEqual(first[assert_key]["cutoff"], second[assert_key]["cutoff"])
        self.assertNotEqual(first[assert_key]["targetHeldoutAboveCutoffFraction"],
                            second[assert_key]["targetHeldoutAboveCutoffFraction"])
        self.assertEqual(first["labelDistribution"]["sourceTrain"],
                         second["labelDistribution"]["sourceTrain"])

    def test_zero_source_p90_change_is_unavailable(self):
        source = np.array([3., 3., 3., 3.])
        row = source_target_shift_audit(source, source, [4., 5.], [3., 3.], [3., 3.])
        self.assertEqual(row["oneHourAbsoluteChange"]["status"], "unavailable")
        self.assertIn("zero", row["oneHourAbsoluteChange"]["reason"])
        self.assertEqual(row["labelDistribution"]["targetHeldout"]["median"], 4.5)

    def test_strict_cutoff_equality_is_not_a_jump(self):
        source_y = np.array([2., 2., 2., 2.])
        row = source_target_shift_audit(source_y, np.zeros(4), [2., 2.], [0., 0.], [1., 1.])
        info = row["oneHourAbsoluteChange"]
        self.assertEqual(info["status"], "assessed_not_deployed")
        self.assertEqual(info["aboveCutoff"]["samples"], 0)
        self.assertIsNone(info["aboveCutoff"]["selectedMae"])
        self.assertEqual(info["atOrBelowCutoff"]["samples"], 2)

    def test_perfect_forecast_error_share_is_undefined_not_zero(self):
        row = source_target_shift_audit([0., 1., 2., 3.], [0., 0., 0., 0.],
                                         [1., 10.], [0., 0.], [1., 10.])
        self.assertIsNone(row["oneHourAbsoluteChange"]["selectedAbsoluteErrorShareAboveCutoff"])

    def test_bad_arrays_are_rejected(self):
        cases = [
            ([1., 2.], [1.], [3.], [2.], [3.]),
            ([1., math.nan], [1., 2.], [3.], [2.], [3.]),
            ([1., 2.], [1., 2.], [], [], []),
            ([[1., 2.]], [[1., 2.]], [3.], [2.], [3.]),
            ([1., 2.], [1., 2.], [3.], [2.], [math.inf]),
        ]
        for values in cases:
            with self.subTest(values=values), self.assertRaises(ValueError):
                source_target_shift_audit(*values)


class IntegrationTests(unittest.TestCase):
    def test_shift_audit_uses_source_training_and_matches_target_holdout(self):
        source = pond(n=240, include_salinity=False)
        target = pond(n=240, offset=2, include_salinity=False)
        with patch("ai.forecasting.multivariate_transfer.RandomForestRegressor", FastRegressor):
            report = evaluate_multivariate_transfer(source, target, source_id="p3", target_id="p4", step_seconds=3600)
        for code in ("DO", "PH", "TEMPERATURE"):
            entry = report["results"][code]
            audit = entry["shiftDiagnostics"]
            self.assertEqual(audit["sourceTrainSamples"], entry["comparableSamples"]["sourceTrain"])
            self.assertEqual(audit["targetHeldoutSamples"], entry["comparableSamples"]["targetHeldout"])
            self.assertEqual(audit["oneHourAbsoluteChange"]["cutoffDefinition"],
                             "source_train_absolute_60min_change_p90_strictly_greater")
            self.assertFalse(entry["targetLabelsUsedForModelSelection"])
            self.assertAlmostEqual(entry["targetDiagnostics"]["selected"]["mae"],
                                   entry["selectedTargetHeldout"]["mae"])
        self.assertNotIn("shiftDiagnostics", report["results"]["SALINITY"])

    def test_target_label_changes_do_not_change_model_selection_or_cutoff(self):
        source = pond(n=240, include_salinity=False)
        target = pond(n=240, offset=2, include_salinity=False)
        with patch("ai.forecasting.multivariate_transfer.RandomForestRegressor", FastRegressor):
            first = evaluate_multivariate_transfer(source, target, source_id="p3", target_id="p4", step_seconds=3600)
            for code in target:
                target[code] = {t: v + (t / 3600) * .4 for t, v in target[code].items()}
            second = evaluate_multivariate_transfer(source, target, source_id="p3", target_id="p4", step_seconds=3600)
        for code in ("DO", "PH", "TEMPERATURE"):
            before, after = first["results"][code], second["results"][code]
            self.assertEqual(before["validation"], after["validation"])
            self.assertEqual(before["selectedOnSourceValidation"], after["selectedOnSourceValidation"])
            self.assertEqual(before["shiftDiagnostics"]["oneHourAbsoluteChange"]["cutoff"],
                             after["shiftDiagnostics"]["oneHourAbsoluteChange"]["cutoff"])

    def test_cli_summary_prints_fixed_cutoff_change_results(self):
        # Confirm the printed diagnostic remains post-selection, not an inference API.
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as temp:
            with patch("ai.forecasting.multivariate_transfer.RandomForestRegressor", FastRegressor):
                report = evaluate_multivariate_transfer(
                    pond(n=240, include_salinity=False), pond(n=240, offset=2, include_salinity=False),
                    source_id="p3", target_id="p4", step_seconds=3600)
            path = Path(temp) / "report.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                self.assertEqual(print_report(["--input", str(path)]), 0)
            self.assertIn("large-change fraction=", stream.getvalue())
            self.assertIn("SALINITY: unavailable", stream.getvalue())
            self.assertIn("RESEARCH ONLY", stream.getvalue())


if __name__ == "__main__":
    unittest.main()
