import tempfile
import unittest
import zipfile
from pathlib import Path
import numpy as np

from ai.forecasting.experiment import (
    build_windows,
    load_kaggle,
    load_monteria,
    parse_clock,
    parse_measurement,
    purged_split,
)


class ForecastingTests(unittest.TestCase):
    def test_source_clock_is_not_assumed_to_be_utc(self):
        self.assertEqual(
            parse_clock("2021-06-19 10:00:04 CET", "kaggle"),
            parse_clock("2021-06-19T10:00:04", "monteria"),
        )

    def test_invalid_measurements_are_excluded_by_parameter(self):
        self.assertIsNone(parse_measurement("-127", "TEMPERATURE"))
        self.assertIsNone(parse_measurement("40.01", "DO"))
        self.assertIsNone(parse_measurement("nan", "PH"))
        self.assertEqual(parse_measurement("7.2", "PH"), 7.2)

    def test_target_is_exactly_sixty_minutes_ahead(self):
        values = {i * 300: 5 + i / 100 for i in range(250)}
        x, y, origin, target = build_windows(values, 300)
        self.assertEqual(len(y), 250 - 12 - 5)
        self.assertTrue(np.all(target - origin == 3600))
        self.assertEqual(y[0], values[int(target[0])])
        self.assertEqual(x[0, 0], values[int(origin[0])])

    def test_gaps_do_not_get_interpolated(self):
        values = {i * 300: 5 + i / 100 for i in range(250)}
        del values[20 * 300]
        _, _, origins, _ = build_windows(values, 300)
        self.assertNotIn(20 * 300, origins)
        self.assertNotIn(21 * 300, origins)
        self.assertNotIn(8 * 300, origins)

    def test_train_validation_and_test_are_chronologically_purged(self):
        values = {i * 300: 5 + i / 100 for i in range(250)}
        _, _, origins, targets = build_windows(values, 300)
        split = purged_split(origins, targets)
        self.assertLess(targets[split["train"][-1]], origins[split["validation"][0]])
        self.assertLess(targets[split["validation"][-1]], origins[split["test"][0]])
        self.assertTrue(all(len(v) > 20 for v in split.values()))


if __name__ == "__main__":
    unittest.main()

class LoaderTests(unittest.TestCase):
    def test_monteria_duplicate_and_invalid_per_parameter(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "hourly.csv"
            path.write_text(
                "timestamp,DO,PH,TEMPERATURE,TURBIDITY\n"
                "2024-01-01T00:00:00,5,7,25,1\n"
                "2024-01-01T00:00:00,7,-1,27,1\n"
                "2024-01-01T01:00:00,6,8,-127,1\n",
                encoding="utf-8",
            )
            data, stats = load_monteria(path)
            at_zero = parse_clock("2024-01-01T00:00:00", "monteria")
            self.assertEqual(data["DO"][at_zero], 6.0)
            self.assertEqual(data["PH"][at_zero], 7.0)
            self.assertEqual(stats["invalidOrMissingByParameter"]["TEMPERATURE"], 1)

    def test_kaggle_bucket_completion_and_invalid_exclusion(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr(
                    "IoTPond3.csv",
                    "created_at,Dissolved Oxygen(g/ml),PH,Temperature(C)\n"
                    "2021-06-19 00:00:01 CET,4,7,24\n"
                    "2021-06-19 00:04:59 CET,8,8,-127\n"
                    "2021-06-19 00:05:00 CET,6,9,26\n",
                )
            data, stats = load_kaggle(path, "IoTPond3.csv")
            end = parse_clock("2021-06-19T00:05:00", "monteria")
            self.assertEqual(data["DO"][end], 6.0)
            self.assertEqual(data["TEMPERATURE"][end], 25.0)
            self.assertEqual(stats["invalidOrMissingByParameter"]["TEMPERATURE"], 1)
