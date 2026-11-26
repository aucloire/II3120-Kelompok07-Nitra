"""Independent artificial trajectory and parameter-specific artifact tests."""

import copy
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ai.demo.auxiliary import AUX_CODES, UNITS, dataset, train_parameter
from ai.demo.inference import ForecastUnavailable, load_model, predict, validate_history


def sample(code):
    now = datetime.now(timezone.utc)
    base = 7.6 if code == "PH" else 28.0
    rows = [{"readingId": f"sample-{i}", "parameterCode": code, "unit": UNITS[code],
             "value": base + i * .01, "sourceType": "simulation", "sourceIdentifier": "SIM-DEMO-001",
             "deviceId": None, "validationStatus": "valid",
             "recordedAt": (now - timedelta(minutes=5 * (11-i))).isoformat()} for i in range(12)]
    return {"pondId": "P001", "readings": rows}, now


class TestAuxiliaryModels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        root = os.getenv("NITRA_DEMO_TEST_AUX_ROOT")
        cls.root = Path(root or cls.tmp.name)
        if not root:
            for code in AUX_CODES:
                train_parameter(code, cls.root / code.lower())

    def test_disjoint_reproducible_scenarios(self):
        for code in AUX_CODES:
            data = dataset(code)
            self.assertEqual(data, dataset(code))
            self.assertEqual([len(s) for s in data.values()], [36, 12, 12])
            self.assertEqual(len({tuple(s) for split in data.values() for s in split}), 60)
            self.assertTrue(all(len(s) == 288 for split in data.values() for s in split))

    def test_validation_selection_and_test_metadata(self):
        for code in AUX_CODES:
            _, manifest = load_model(self.root / code.lower(), trusted_local_artifacts=True, parameter_code=code)
            report = manifest["evaluation"]
            chosen = report["selectedModel"]
            self.assertLess(report["validation"][chosen]["mae"], report["validation"]["persistence"]["mae"])
            self.assertEqual(report["windowCounts"], {"train": 9540, "validation": 3180, "test": 3180})
            self.assertFalse(manifest["deploymentEligible"])

    def test_inference_correct_parameter_and_units(self):
        for code in AUX_CODES:
            data, now = sample(code)
            result = predict(data, self.root / code.lower(), trusted_local_artifacts=True,
                             now=now, parameter_code=code)
            self.assertEqual(result["parameterCode"], code)
            self.assertEqual(result["unit"], UNITS[code])
            self.assertEqual(result["targetAt"], (now + timedelta(hours=1)).isoformat())
            self.assertFalse(result["writesPerformed"])

    def test_cross_parameter_and_untrusted_artifacts_rejected(self):
        with self.assertRaises(ForecastUnavailable):
            load_model(self.root / "ph", trusted_local_artifacts=True, parameter_code="TEMPERATURE")
        with self.assertRaises(ForecastUnavailable):
            load_model(self.root / "ph", parameter_code="PH")

    def test_physical_pond_and_wrong_sources_rejected(self):
        data, now = sample("PH")
        bad = copy.deepcopy(data)
        bad["pondId"] = "P-HYBRID"
        with self.assertRaises(ForecastUnavailable):
            validate_history(bad, now, "PH")
        data["readings"][-1]["sourceType"] = "iot"
        with self.assertRaises(ForecastUnavailable):
            validate_history(data, now, "PH")

    def test_explicit_ph_unit_and_range_required(self):
        data, now = sample("PH")
        bad = copy.deepcopy(data)
        del bad["readings"][-1]["unit"]
        with self.assertRaises(ForecastUnavailable):
            validate_history(bad, now, "PH")
        data["readings"][-1]["value"] = 14.1
        with self.assertRaises(ForecastUnavailable):
            validate_history(data, now, "PH")

    def test_salinity_not_supported(self):
        data, now = sample("PH")
        with self.assertRaises(ForecastUnavailable):
            validate_history(data, now, "SALINITY")

    def test_no_overwrite(self):
        with self.assertRaises(ValueError):
            train_parameter("PH", self.root / "ph")
