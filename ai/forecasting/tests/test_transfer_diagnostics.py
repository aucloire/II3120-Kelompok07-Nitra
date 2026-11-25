"""Research diagnostics must not change model choice or imply sensor validity."""

import contextlib
import io
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from ai.forecasting.multivariate_transfer import evaluate_multivariate_transfer
from ai.forecasting.tests.test_multivariate_transfer import FastRegressor, pond
from ai.forecasting.transfer_diagnostics import (
    heldout_diagnostics,
    main,
    past_flatline_flags,
)


class PastOnlyFlatlineTests(unittest.TestCase):
    def test_long_exact_run_flag_requires_only_past_observations(self):
        readings = {i * 300: 5.0 for i in range(45)}
        origins = np.array([34 * 300, 35 * 300, 36 * 300, 40 * 300], dtype=np.int64)
        flags = past_flatline_flags(readings, origins, 300)
        np.testing.assert_array_equal(flags, [False, True, True, True])
        readings[41 * 300] = 7.0  # a future reading must not affect earlier flags
        np.testing.assert_array_equal(flags, past_flatline_flags(readings, origins, 300))

    def test_a_missing_bucket_breaks_the_flatline(self):
        readings = {i * 300: 5.0 for i in range(80)}
        del readings[35 * 300]
        flags = past_flatline_flags(readings, np.array([36 * 300, 70 * 300, 71 * 300]), 300)
        np.testing.assert_array_equal(flags, [False, False, True])

    def test_hourly_threshold_and_invalid_times(self):
        readings = {i * 3600: 5.0 for i in range(10)}
        np.testing.assert_array_equal(
            past_flatline_flags(readings, np.array([3600, 7200, 10800]), 3600),
            [False, True, True]
        )
        with self.assertRaises(ValueError):
            past_flatline_flags(readings, np.array([3600, 0]), 3600)
        with self.assertRaises(ValueError):
            past_flatline_flags(readings, np.array([0, 1]), 300, minimum_minutes=1)


class HeldoutErrorTests(unittest.TestCase):
    def test_chronological_errors_and_p90_are_computed_on_heldout(self):
        actual = np.arange(10, dtype=float)
        baseline = actual + 1
        predicted = actual + np.arange(10)
        origin = np.arange(10, dtype=np.int64) * 3600
        report = heldout_diagnostics(actual, predicted, baseline, origin, origin + 3600,
                                     {int(t): float(i) for i, t in enumerate(origin)}, 3600)
        self.assertEqual(sum(x["samples"] for x in report["chronologicalParts"]), 10)
        self.assertEqual(report["chronologicalParts"][0]["samples"], 4)
        self.assertAlmostEqual(report["selected"]["mae"], 4.5)
        self.assertAlmostEqual(report["selected"]["absoluteErrorP90"], 8.1)
        self.assertAlmostEqual(report["selected"]["absoluteErrorMax"], 9)
        self.assertEqual(report["pastOnlyExactFlatline"]["flaggedOrigins"], 0)
        self.assertIsNone(report["pastOnlyExactFlatline"]["flagged"]["selected"])

    def test_flagged_and_unflagged_errors_are_independent(self):
        origin = np.arange(7, dtype=np.int64) * 3600
        readings = {int(t): (5.0 if i < 4 else float(i)) for i, t in enumerate(origin)}
        actual = np.arange(7, dtype=float)
        predicted = actual + 1
        report = heldout_diagnostics(actual, predicted, actual, origin, origin + 3600, readings, 3600)
        audit = report["pastOnlyExactFlatline"]
        self.assertEqual(audit["flaggedOrigins"], 2)  # i=2 and i=3
        self.assertEqual(audit["flagged"]["samples"], 2)
        self.assertEqual(audit["notFlagged"]["samples"], 5)
        self.assertAlmostEqual(audit["flagged"]["selected"]["mae"], 1)

    def test_bad_alignment_is_rejected(self):
        actual = np.array([1., 2.])
        prediction = np.array([1., 2.])
        origin = np.array([0, 3600], dtype=np.int64)
        with self.assertRaises(ValueError):
            heldout_diagnostics(actual, prediction[:1], actual, origin, origin + 3600, {}, 3600)
        with self.assertRaises(ValueError):
            heldout_diagnostics(actual, prediction, actual, origin, origin - 3600, {}, 3600)
        with self.assertRaises(ValueError):
            heldout_diagnostics(np.array([math.nan, 2]), prediction, actual,
                                 origin, origin + 3600, {}, 3600)


class IntegrationTests(unittest.TestCase):
    def test_diagnostics_match_selected_heldout_without_reselecting(self):
        a, b = pond(n=240, include_salinity=False), pond(n=240, offset=2, include_salinity=False)
        with patch("ai.forecasting.multivariate_transfer.RandomForestRegressor", FastRegressor):
            report = evaluate_multivariate_transfer(a, b, source_id="source", target_id="target", step_seconds=3600)
        for code in ("DO", "PH", "TEMPERATURE"):
            row = report["results"][code]
            diagnostic = row["targetDiagnostics"]
            self.assertEqual(diagnostic["samples"], row["comparableSamples"]["targetHeldout"])
            self.assertAlmostEqual(diagnostic["selected"]["mae"], row["selectedTargetHeldout"]["mae"])
            self.assertAlmostEqual(diagnostic["persistence"]["mae"], row["targetHeldout"]["persistence"]["mae"])
            self.assertFalse(row["targetLabelsUsedForModelSelection"])
        self.assertNotIn("targetDiagnostics", report["results"]["SALINITY"])

    def test_text_summary_requires_research_report(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "report.json"
            path.write_text(json.dumps({"schemaVersion": "unknown", "deploymentEligible": True}), encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main(["--input", str(path)])
            with patch("ai.forecasting.multivariate_transfer.RandomForestRegressor", FastRegressor):
                report = evaluate_multivariate_transfer(
                    pond(n=240, include_salinity=False), pond(n=240, offset=2, include_salinity=False),
                    source_id="source", target_id="target", step_seconds=3600)
            path.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(main(["--input", str(path)]), 0)


if __name__ == "__main__":
    unittest.main()
