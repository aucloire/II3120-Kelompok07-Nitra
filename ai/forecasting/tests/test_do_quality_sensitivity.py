"""Leakage and provenance checks for controlled DO training-sensitivity research."""

import copy
import csv
import io
import zipfile
from datetime import datetime, timedelta
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sklearn.dummy import DummyRegressor

from ai.forecasting.constant_run_audit import SCHEMA_VERSION as RUN_SCHEMA, parameter_run_audit
from ai.forecasting.do_quality_sensitivity import (
    evaluate_do_training_sensitivity, main, past_constant_origins,
)
from ai.forecasting.horizon_models import CANDIDATE_ORDER
from ai.forecasting.multi_horizon import evaluate_multi_horizon
from ai.forecasting.experiment import load_kaggle
from ai.forecasting.transfer_validation import _checksum


def dummy_models():
    return {"ridge": DummyRegressor(strategy="mean"),
            "gradientBoosting": DummyRegressor(strategy="median"),
            "randomForest": DummyRegressor(strategy="constant", constant=5.0)}


def histories():
    source, target = {}, {}
    for index, parameter in enumerate(("DO", "PH", "TEMPERATURE")):
        source[parameter] = {
            i * 3600: 4.5 + index * 3 + 0.02 * math.sin(i / 11) + 0.002 * i
            for i in range(820)
        }
        target[parameter] = {
            i * 3600: 5.5 + index * 3 + 0.015 * math.sin(i / 13) + 0.003 * i
            for i in range(820)
        }
    for i in range(40, 300):
        source["DO"][i * 3600] = 5.08
    return source, target


def fixture():
    source, target = histories()
    experiment = evaluate_multi_horizon(
        source, target, source_id="IoTPond3.csv", target_id="IoTPond4.csv",
        step_seconds=3600, horizons=(1, 3), selection_method="walk_forward",
        source_audit={"accepted": "source"}, target_audit={"accepted": "target"},
    )
    experiment["source"]["sha256"] = "a" * 64
    experiment["target"]["sha256"] = "b" * 64
    audit = {
        "schemaVersion": RUN_SCHEMA, "researchOnly": True, "deploymentEligible": False,
        "minimumConstantRunMinutes": 180,
        "provenance": {
            "source": {"pondId": "IoTPond3.csv", "sha256": "a" * 64},
            "target": {"pondId": "IoTPond4.csv", "sha256": "b" * 64},
        },
        "results": {
            "source": {"DO": parameter_run_audit(source, "DO", step_seconds=3600)},
            "target": {"DO": parameter_run_audit(target, "DO", step_seconds=3600)},
        },
    }
    return source, target, experiment, audit


class PastConstantFlagTests(unittest.TestCase):
    def test_current_origin_is_flagged_only_after_threshold(self):
        flags = past_constant_origins({0: 5.08, 300: 5.08, 600: 5.08, 900: 5.08},
                                      step_seconds=300, minimum_minutes=15)
        self.assertEqual(flags, {600, 900})

    def test_cannot_see_future_samples(self):
        early = {0: 5.08, 300: 5.08}
        future = {**early, 600: 5.08, 900: 5.08}
        self.assertFalse(past_constant_origins(early, step_seconds=300, minimum_minutes=15))
        self.assertEqual(past_constant_origins(future, step_seconds=300, minimum_minutes=15),
                         {600, 900})

    def test_missing_bucket_breaks_streak(self):
        observed = {0: 5.08, 300: 5.08, 900: 5.08, 1200: 5.08, 1500: 5.08}
        self.assertEqual(past_constant_origins(observed, step_seconds=300,
                                               minimum_minutes=15), {1500})

    def test_value_change_breaks_streak(self):
        observed = {0: 5.08, 300: 5.08, 600: 5.08, 900: 5.09, 1200: 5.09, 1500: 5.09}
        self.assertEqual(past_constant_origins(observed, step_seconds=300,
                                               minimum_minutes=15), {600, 1500})

    def test_not_specific_to_observed_508(self):
        self.assertEqual(past_constant_origins({0: 7.3, 300: 7.3, 600: 7.3},
                                               step_seconds=300, minimum_minutes=15), {600})

    def test_off_grid_timestamp_breaks_streak(self):
        observed = {0: 3.0, 300: 3.0, 450: 3.0, 600: 3.0, 900: 3.0, 1200: 3.0}
        self.assertEqual(past_constant_origins(observed, step_seconds=300,
                                               minimum_minutes=15), {1200})

    def test_bad_mixed_type_timestamp_rejected_cleanly(self):
        with self.assertRaisesRegex(ValueError, "integer timestamps"):
            past_constant_origins({0: 5.0, "bad": 5.0},
                                  step_seconds=300, minimum_minutes=15)

    def test_invalid_values_and_thresholds_rejected(self):
        for invalid in (0, -5, 7, True, 1.5):
            with self.subTest(threshold=invalid), self.assertRaises(ValueError):
                past_constant_origins({0: 1}, step_seconds=300, minimum_minutes=invalid)
        for invalid in (300.0, 360, 400):
            with self.subTest(step=invalid), self.assertRaises(ValueError):
                past_constant_origins({0: 1}, step_seconds=invalid, minimum_minutes=15)
        for invalid in (float('nan'), float('inf'), True):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                past_constant_origins({0: invalid}, step_seconds=300, minimum_minutes=15)


class ControlledComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", dummy_models):
            cls.source, cls.target, cls.experiment, cls.audit = fixture()

    def evaluate(self, experiment=None, audit=None, source=None, target=None):
        with mock.patch("ai.forecasting.do_quality_sensitivity.candidate_estimators", dummy_models):
            return evaluate_do_training_sensitivity(
                self.source if source is None else source,
                self.target if target is None else target,
                experiment=self.experiment if experiment is None else experiment,
                run_audit=self.audit if audit is None else audit, step_seconds=3600,
            )

    def test_all_candidates_scored_on_same_unchanged_holdouts(self):
        report = self.evaluate()
        self.assertTrue(report["researchOnly"])
        self.assertFalse(report["deploymentEligible"])
        self.assertFalse(report["modelSelectionChanged"])
        self.assertEqual(report["source"]["pastOnlyFlaggedObservedOrigins"], 258)
        for h, row in report["results"].items():
            self.assertEqual(row["status"], "research_comparison_only")
            self.assertEqual(row["sourceTrainAll"] - row["sourceTrainRetained"], row["sourceTrainExcluded"])
            self.assertGreater(row["sourceTrainExcluded"], 0)
            self.assertEqual(row["targetHoldoutSamplesUnchanged"],
                             self.experiment["results"]["DO"][h]["samples"]["targetHeldout"])
            self.assertEqual(set(row["candidates"]), set(CANDIDATE_ORDER))
            for candidate, scores in row["candidates"].items():
                self.assertEqual(scores["unfilteredTrain"]["targetHeldout"],
                                 self.experiment["results"]["DO"][h]["targetHeldout"][candidate])
            self.assertEqual(row["targetPastOnlyStrata"]["flagged"]["samples"], 0)
            self.assertEqual(row["targetPastOnlyStrata"]["unflagged"]["samples"],
                             row["targetHoldoutSamplesUnchanged"])

    def test_reverse_direction_matches_forward_audit_identity(self):
        source, target = self.target, self.source
        with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", dummy_models):
            reverse = evaluate_multi_horizon(
                source, target, source_id="IoTPond4.csv", target_id="IoTPond3.csv",
                step_seconds=3600, horizons=(1,), selection_method="walk_forward",
            )
        reverse["source"]["sha256"] = "b" * 64
        reverse["target"]["sha256"] = "a" * 64
        result = self.evaluate(experiment=reverse, source=source, target=target)["results"]["60"]
        self.assertEqual(result["sourceTrainExcluded"], 0)
        self.assertTrue(result["maskedTrainingIdenticalToControl"])
        self.assertEqual(result["targetPastOnlyStrata"]["flagged"]["samples"], 0)
        for scores in result["candidates"].values():
            self.assertEqual(scores["maskedTrain"], scores["unfilteredTrain"])

    def test_source_selected_model_not_rechosen(self):
        report = self.evaluate()
        for h, row in report["results"].items():
            self.assertEqual(row["fixedSourceSelectedCandidate"],
                             self.experiment["results"]["DO"][h]["selectedOnSourceValidation"])

    def test_rejects_mismatched_experiment_sha(self):
        experiment = copy.deepcopy(self.experiment)
        experiment["source"]["sha256"] = "c" * 64
        with self.assertRaisesRegex(ValueError, "SHA256"):
            self.evaluate(experiment=experiment)

    def test_rejects_mismatched_audit_counts(self):
        audit = copy.deepcopy(self.audit)
        audit["results"]["source"]["DO"]["pastOnlyFlaggedOrigins"] += 1
        with self.assertRaisesRegex(ValueError, "counts"):
            self.evaluate(audit=audit)

    def test_rejects_audit_threshold_tampering(self):
        audit = copy.deepcopy(self.audit)
        audit["minimumConstantRunMinutes"] = 60
        with self.assertRaisesRegex(ValueError, "180-minute"):
            self.evaluate(audit=audit)

    def test_rejects_non_walkforward_input(self):
        experiment = copy.deepcopy(self.experiment)
        experiment["selection"]["method"] = "single_split"
        with self.assertRaisesRegex(ValueError, "walk-forward"):
            self.evaluate(experiment=experiment)

    def test_rejects_tampered_control_scores(self):
        experiment = copy.deepcopy(self.experiment)
        experiment["results"]["DO"]["60"]["targetHeldout"]["ridge"]["mae"] += 0.1
        with self.assertRaisesRegex(ValueError, "differs"):
            self.evaluate(experiment=experiment)

    def test_rejects_missing_do_horizon_record(self):
        experiment = copy.deepcopy(self.experiment)
        del experiment["results"]["DO"]["60"]
        with self.assertRaisesRegex(ValueError, "missing DO experiment"):
            self.evaluate(experiment=experiment)

    def test_rejects_modified_feature_schema(self):
        experiment = copy.deepcopy(self.experiment)
        experiment["results"]["DO"]["60"]["featureNames"] = []
        with self.assertRaisesRegex(ValueError, "feature schema"):
            self.evaluate(experiment=experiment)

    def test_rejects_inconsistent_target_data_without_silent_reuse(self):
        target = copy.deepcopy(self.target)
        target["DO"][780 * 3600] += 4
        with self.assertRaises(ValueError):
            self.evaluate(target=target)

    def test_cli_writes_research_only_report(self):
        with tempfile.TemporaryDirectory() as d:
            directory = Path(d)
            experiment_path = directory / "experiment.json"
            audit_path = directory / "audit.json"
            output_path = directory / "new" / "sensitivity.json"
            source_path = directory / "source.csv"
            target_path = directory / "target.csv"
            experiment = copy.deepcopy(self.experiment)
            audit = copy.deepcopy(self.audit)
            experiment["source"]["pondId"] = str(source_path.resolve())
            experiment["target"]["pondId"] = str(target_path.resolve())
            audit["provenance"]["source"]["pondId"] = str(source_path.resolve())
            audit["provenance"]["target"]["pondId"] = str(target_path.resolve())
            experiment_path.write_text(json.dumps(experiment), encoding="utf-8")
            audit_path.write_text(json.dumps(audit), encoding="utf-8")

            def fake_loader(path):
                return (self.source, {"accepted": "source"}) if path == source_path else (self.target, {"accepted": "target"})

            def fake_checksum(path, member=None):
                return "a" * 64 if path == source_path else "b" * 64 if path == target_path else "c" * 64

            with (mock.patch("ai.forecasting.do_quality_sensitivity.load_monteria", side_effect=fake_loader),
                  mock.patch("ai.forecasting.do_quality_sensitivity._checksum", side_effect=fake_checksum),
                  mock.patch("ai.forecasting.do_quality_sensitivity.candidate_estimators", dummy_models)):
                main(["--dataset", "hourly", "--source", str(source_path),
                      "--target", str(target_path), "--experiment", str(experiment_path),
                      "--run-audit", str(audit_path), "--output", str(output_path)])
            result = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertTrue(result["researchOnly"])
            self.assertFalse(result["deploymentEligible"])
            self.assertIn("60", result["results"])


class KaggleZipIntegration(unittest.TestCase):
    def test_actual_zip_loader_and_checksum_sensitivity_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            archive_path = folder / "two-ponds.zip"
            members = ("IoTPond3.csv", "IoTPond4.csv")
            with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for pond_id, member in enumerate(members):
                    buffer = io.StringIO()
                    writer = csv.writer(buffer)
                    writer.writerow(["created_at", "Dissolved Oxygen(g/ml)", "PH", "Temperature(C)"])
                    for i in range(5500):
                        stamp = (datetime(2021, 6, 19) + timedelta(minutes=5 * i))
                        do = (5.08 if pond_id == 0 and 600 <= i < 2400 else
                              4.3 + pond_id + 0.03 * math.sin(i / 50))
                        writer.writerow([f"{stamp.isoformat(sep=' ')} CEST", do,
                                         7.3 + 0.01 * math.sin(i / 100),
                                         24 + 0.02 * math.cos(i / 80)])
                    archive.writestr(member, buffer.getvalue())
            source, src_loader = load_kaggle(archive_path, members[0])
            target, tgt_loader = load_kaggle(archive_path, members[1])
            with mock.patch("ai.forecasting.multi_horizon.candidate_estimators", dummy_models):
                experiment = evaluate_multi_horizon(
                    source, target, source_id=members[0], target_id=members[1],
                    step_seconds=300, horizons=(1,), selection_method="walk_forward",
                    source_audit=src_loader, target_audit=tgt_loader,
                )
            for side, member in (("source", members[0]), ("target", members[1])):
                experiment[side]["sha256"] = _checksum(archive_path, member)
            audit = {
                "schemaVersion": RUN_SCHEMA, "researchOnly": True,
                "deploymentEligible": False, "minimumConstantRunMinutes": 180,
                "provenance": {
                    side: {"pondId": members[index], "sha256": _checksum(archive_path, members[index])}
                    for index, side in enumerate(("source", "target"))
                },
                "results": {
                    "source": {"DO": parameter_run_audit(source, "DO", step_seconds=300)},
                    "target": {"DO": parameter_run_audit(target, "DO", step_seconds=300)},
                },
            }
            experiment_path = folder / "walk-forward.json"
            audit_path = folder / "runs.json"
            out_path = folder / "report.json"
            experiment_path.write_text(json.dumps(experiment), encoding="utf-8")
            audit_path.write_text(json.dumps(audit), encoding="utf-8")
            args = ["--dataset", "kaggle", "--input", str(archive_path),
                    "--experiment", str(experiment_path), "--run-audit", str(audit_path),
                    "--output", str(out_path)]
            with mock.patch("ai.forecasting.do_quality_sensitivity.candidate_estimators", dummy_models):
                main(args)
            report = json.loads(out_path.read_text(encoding="utf-8"))
            row = report["results"]["60"]
            self.assertGreater(row["sourceTrainExcluded"], 0)
            self.assertEqual(row["status"], "research_comparison_only")
            self.assertEqual(row["targetPastOnlyStrata"]["flagged"]["samples"], 0)
            # Even one altered CSV byte invalidates the original experiment provenance.
            with zipfile.ZipFile(archive_path, "a") as archive:
                # Add unrelated extra file: source-member hashes stay the same.
                archive.writestr("extra.txt", "extra metadata")
            with mock.patch("ai.forecasting.do_quality_sensitivity.candidate_estimators", dummy_models):
                main(args)
            altered_archive = folder / "altered.zip"
            with zipfile.ZipFile(archive_path) as archive, zipfile.ZipFile(altered_archive, "w") as modified:
                for member in members:
                    data = archive.read(member)
                    if member == members[0]:
                        data = data.replace(b"5.08", b"5.09", 1)
                    modified.writestr(member, data)
            with self.assertRaises(SystemExit):
                main(["--dataset", "kaggle", "--input", str(altered_archive),
                      "--experiment", str(experiment_path), "--run-audit", str(audit_path),
                      "--output", str(folder / "should-not-exist.json")])
            self.assertFalse((folder / "should-not-exist.json").exists())


if __name__ == "__main__":
    unittest.main()
