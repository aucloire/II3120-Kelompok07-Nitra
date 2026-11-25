"""Leakage, missing-target and CLI tests for independent pond transfer research."""

import csv
import json
import math
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from ai.forecasting.transfer_validation import evaluate_transfer, main


class PondTransferTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)

    def series(self, *, offset: float = 0.0, with_salinity: bool = True,
               length: int = 260, step: int = 3600) -> dict:
        data = {code: {} for code in ("DO", "PH", "TEMPERATURE", "SALINITY")}
        for i in range(length):
            stamp = i * step
            cycle = math.sin(i * 2 * math.pi / 24 + offset)
            data["DO"][stamp] = 5.5 + cycle + offset / 10
            data["PH"][stamp] = 7.4 + cycle / 8 + offset / 20
            data["TEMPERATURE"][stamp] = 27 + cycle * 2 + offset / 2
            if with_salinity:
                data["SALINITY"][stamp] = 30 + cycle / 2 + offset
        return data

    def evaluate(self, source: dict | None = None, target: dict | None = None, *, step=3600) -> dict:
        return evaluate_transfer(
            source or self.series(), target or self.series(offset=0.7),
            source_id="pond-a", target_id="pond-b", step_seconds=step,
        )

    def write_hourly(self, name: str, data: dict, *, include_salinity: bool) -> Path:
        path = self.directory / name
        codes = ["DO", "PH", "TEMPERATURE"] + (["SALINITY"] if include_salinity else [])
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["timestamp", *codes])
            for second in sorted(data["DO"]):
                timestamp = datetime(2024, 1, 1) + timedelta(seconds=second)
                writer.writerow([timestamp.isoformat(), *(data[p].get(second, "") for p in codes)])
        return path

    def test_all_four_targets_evaluated_independently(self):
        report = self.evaluate()
        self.assertTrue(report["researchOnly"])
        self.assertFalse(report["deploymentEligible"])
        self.assertEqual(set(report["results"]), {"DO", "PH", "TEMPERATURE", "SALINITY"})
        for value in report["results"].values():
            self.assertEqual(value["status"], "evaluated_not_deployed")
            self.assertGreater(value["samples"]["targetHeldout"], 20)
            self.assertEqual(value["selectedTargetHeldout"],
                             value["targetHeldout"][value["selectedOnSourceValidation"]])
            self.assertFalse(value["targetLabelsUsedForModelSelection"])

    def test_missing_salinity_does_not_block_three_other_parameters(self):
        report = self.evaluate(target=self.series(offset=0.7, with_salinity=False))
        self.assertEqual(report["results"]["SALINITY"]["status"], "unavailable")
        for code in ("DO", "PH", "TEMPERATURE"):
            self.assertEqual(report["results"][code]["status"], "evaluated_not_deployed")

    def test_source_validation_selection_ignores_target_labels(self):
        source = self.series()
        original_target = self.series(offset=0.7)
        changed_target = self.series(offset=1.9)
        first = self.evaluate(source=source, target=original_target)
        second = self.evaluate(source=source, target=changed_target)
        for code in first["results"]:
            self.assertEqual(first["results"][code]["selectedOnSourceValidation"],
                             second["results"][code]["selectedOnSourceValidation"])
            self.assertEqual(first["results"][code]["validation"],
                             second["results"][code]["validation"])
        self.assertNotEqual(first["results"]["DO"]["targetHeldout"],
                            second["results"]["DO"]["targetHeldout"])

    def test_identical_pond_history_is_rejected(self):
        series = self.series()
        with self.assertRaisesRegex(ValueError, "duplicated"):
            self.evaluate(source=series, target={k: v.copy() for k, v in series.items()})

    def test_sparse_salinity_is_marked_unavailable(self):
        target = self.series(offset=0.7)
        target["SALINITY"] = dict(list(target["SALINITY"].items())[:25])
        report = self.evaluate(target=target)
        self.assertEqual(report["results"]["SALINITY"]["status"], "unavailable")
        self.assertEqual(report["results"]["DO"]["status"], "evaluated_not_deployed")

    def test_invalid_cadence_or_identical_pond_ids_blocked(self):
        with self.assertRaisesRegex(ValueError, "five-minute"):
            self.evaluate(step=600)
        with self.assertRaisesRegex(ValueError, "distinct ponds"):
            evaluate_transfer(self.series(), self.series(offset=0.7),
                              source_id="pond-a", target_id="pond-a", step_seconds=3600)

    def test_hourly_cli_reads_optional_salinity_and_writes_research_report(self):
        source = self.write_hourly("source.csv", self.series(), include_salinity=True)
        target = self.write_hourly("target.csv", self.series(offset=0.7), include_salinity=True)
        output = self.directory / "research" / "transfer.json"
        self.assertEqual(main(["--dataset", "hourly", "--source", str(source),
                               "--target", str(target), "--output", str(output)]), 0)
        doc = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(doc["results"]["SALINITY"]["status"], "evaluated_not_deployed")
        self.assertNotEqual(doc["source"]["sha256"], doc["target"]["sha256"])

    def test_kaggle_cli_is_explicit_about_absent_salinity(self):
        archive = self.directory / "ponds.zip"
        with zipfile.ZipFile(archive, "w") as output_zip:
            for member, offset in (("IoTPond3.csv", 0.1), ("IoTPond4.csv", 0.9)):
                data = self.series(offset=offset, step=300, length=260)
                rows = ["created_at,Dissolved Oxygen(g/ml),PH,Temperature(C)"]
                for second in sorted(data["DO"]):
                    timestamp = datetime(2021, 1, 1) + timedelta(seconds=second)
                    rows.append(f"{timestamp:%Y-%m-%d %H:%M:%S} CET,{data['DO'][second]},"
                                f"{data['PH'][second]},{data['TEMPERATURE'][second]}")
                output_zip.writestr(member, "\n".join(rows) + "\n")
        path = self.directory / "report.json"
        self.assertEqual(main(["--dataset", "kaggle", "--input", str(archive),
                               "--output", str(path)]), 0)
        doc = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(doc["results"]["SALINITY"]["status"], "unavailable")
        self.assertEqual(doc["results"]["DO"]["status"], "evaluated_not_deployed")
        self.assertFalse(doc["fieldValidated"])


if __name__ == "__main__":
    unittest.main()
