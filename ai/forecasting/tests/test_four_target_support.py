"""Independent four-target forecasting; absent salinity must never be fabricated."""

import csv
import math
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from ai.forecasting.experiment import (
    FORECAST_PARAMETERS,
    experiment,
    load_monteria,
    parse_clock,
)
from ai.forecasting.export_research import export_models
from ai.forecasting.inference import InferenceUnavailable, load_research_model


class FourTargetForecastingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def source(self, *, with_salinity: bool, rows: int = 240) -> Path:
        path = self.root / ("with_salinity.csv" if with_salinity else "without_salinity.csv")
        columns = ["timestamp", "DO", "PH", "TEMPERATURE"]
        if with_salinity:
            columns.append("SALINITY")
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns)
            writer.writeheader()
            for index in range(rows):
                cycle = math.sin(2 * math.pi * index / 24)
                data = {
                    "timestamp": (datetime(2024, 1, 1) + timedelta(hours=index)).isoformat(),
                    "DO": 6 + cycle,
                    "PH": 7.5 + cycle / 10,
                    "TEMPERATURE": 27 + cycle,
                }
                if with_salinity:
                    data["SALINITY"] = 30 + cycle
                writer.writerow(data)
        return path

    def test_four_parameters_are_declared(self):
        self.assertEqual(set(FORECAST_PARAMETERS), {"DO", "PH", "TEMPERATURE", "SALINITY"})

    def test_missing_salinity_is_unavailable_without_invented_measurements(self):
        observations, audit = load_monteria(self.source(with_salinity=False))
        self.assertEqual(observations["SALINITY"], {})
        self.assertNotIn("SALINITY", audit["availableParameters"])
        report = experiment(observations, 3600, "hourly_test", audit)
        self.assertEqual(report["results"]["SALINITY"]["status"], "unavailable")
        self.assertEqual(report["salinity"]["status"], "unavailable")
        self.assertEqual(set(report["results"]), set(FORECAST_PARAMETERS))

    def test_salinity_csv_is_evaluated_independently(self):
        observations, audit = load_monteria(self.source(with_salinity=True))
        self.assertIn("SALINITY", audit["availableParameters"])
        stamp = parse_clock("2024-01-01T00:00:00", "monteria")
        self.assertAlmostEqual(observations["SALINITY"][stamp], 30.0)
        report = experiment(observations, 3600, "hourly_test", audit)
        self.assertEqual(report["results"]["SALINITY"]["status"], "evaluated_not_deployed")
        self.assertIn("persistence", report["results"]["SALINITY"]["test"])
        self.assertIn("randomForest", report["results"]["SALINITY"]["test"])

    def test_export_does_not_mark_missing_salinity_as_deployed(self):
        source = self.source(with_salinity=False)
        report = export_models(source, self.root / "models")
        self.assertEqual(set(report["parameterAvailability"]), set(FORECAST_PARAMETERS))
        self.assertEqual(report["parameterAvailability"]["SALINITY"]["status"], "unavailable")
        self.assertFalse(report["parameterAvailability"]["SALINITY"]["deploymentEligible"])
        self.assertNotIn("SALINITY", report["models"])
        with self.assertRaises(InferenceUnavailable):
            load_research_model(self.root / "models", "SALINITY")

    def test_export_evaluates_salinity_when_source_has_it(self):
        source = self.source(with_salinity=True)
        report = export_models(source, self.root / "models")
        self.assertIn(report["models"]["SALINITY"]["status"],
                      {"research_selected", "research_rejected"})
        self.assertFalse(report["models"]["SALINITY"]["deploymentEligible"])
        self.assertEqual(report["parameterAvailability"]["SALINITY"]["status"],
                         report["models"]["SALINITY"]["status"])
        self.assertGreater(report["models"]["SALINITY"]["samples"]["test"], 20)


if __name__ == "__main__":
    unittest.main()
