"""Evaluate 60-minute water-quality forecasts with chronological, purged splits."""

import argparse
import csv
import hashlib
import io
import json
import math
import re
import statistics
import sys
import zipfile
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import sklearn
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error

from ai.forecasting.features import FEATURE_COUNT, HISTORY_POINTS, feature_vector, from_epoch

PARAMETERS = ("DO", "PH", "TEMPERATURE")  # Legacy three-parameter sources
FORECAST_PARAMETERS = (*PARAMETERS, "SALINITY")
PLAUSIBLE_RANGES = {"DO": (0, 40), "PH": (0, 14), "TEMPERATURE": (-5, 60), "SALINITY": (0, 70)}
KAGGLE_COLUMNS = {
    "DO": "Dissolved Oxygen(g/ml)",
    "PH": "PH",
    "TEMPERATURE": "Temperature(C)",
}
MONTERIA_COLUMNS = {"DO": "DO", "PH": "PH", "TEMPERATURE": "TEMPERATURE", "SALINITY": "SALINITY"}
EPOCH = datetime(1970, 1, 1)
HORIZON_SECONDS = 3600


def parse_clock(text: str, dataset: str) -> int:
    """Preserve source-local wall-clock time; neither dataset proves a UTC offset."""
    if dataset == "kaggle":
        for suffix in (" CET", " CEST", " UTC"):
            if text.endswith(suffix):
                text = text[: -len(suffix)]
                break
        else:
            raise ValueError(f"Unsupported Kaggle timestamp: {text!r}")
    stamp = datetime.fromisoformat(text.strip())
    if stamp.tzinfo is not None:
        raise ValueError("Input requires consistent source-local naive timestamps")
    return int((stamp - EPOCH).total_seconds())


def parse_measurement(raw: str, parameter: str) -> float | None:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    lower, upper = PLAUSIBLE_RANGES[parameter]
    return value if math.isfinite(value) and lower <= value <= upper else None


def load_monteria(path: Path) -> tuple[dict[str, dict[int, float]], dict]:
    """Read normalized CSV exported from the original Hourly Data Excel sheet."""
    observations: dict[str, dict[int, list[float]]] = {p: defaultdict(list) for p in FORECAST_PARAMETERS}
    bad = {p: 0 for p in FORECAST_PARAMETERS}
    raw_rows = 0
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        required = {"timestamp", *(MONTERIA_COLUMNS[p] for p in PARAMETERS)}
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError(f"Montería CSV requires columns: {sorted(required)}")
        available = {p: col for p, col in MONTERIA_COLUMNS.items() if col in (reader.fieldnames or ())}
        for row in reader:
            raw_rows += 1
            second = parse_clock(row["timestamp"], "monteria")
            if second % 3600:
                raise ValueError("Montería timestamp must be on a whole-hour boundary")
            for parameter, column in available.items():
                value = parse_measurement(row[column], parameter)
                if value is None:
                    bad[parameter] += 1
                    continue
                observations[parameter][second].append(value)
    return (
        {p: {ts: statistics.median(v) for ts, v in rows.items()} for p, rows in observations.items()},
        {"rawRows": raw_rows, "invalidOrMissingByParameter": bad, "sourceTime": "local_unspecified",
         "availableParameters": sorted(available)},
    )


def load_kaggle(path: Path, member: str) -> tuple[dict[str, dict[int, float]], dict]:
    """Use the median of readings in each completed, five-minute time bucket."""
    observations: dict[str, dict[int, list[float]]] = {p: defaultdict(list) for p in PARAMETERS}
    bad = {p: 0 for p in PARAMETERS}
    raw_rows = 0
    excluded_date_only = 0
    with zipfile.ZipFile(path) as archive:
        with archive.open(member) as binary, io.TextIOWrapper(binary, encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            required = {"created_at", *KAGGLE_COLUMNS.values()}
            if not required.issubset(reader.fieldnames or ()):
                raise ValueError(f"Kaggle CSV requires columns: {sorted(required)}")
            for row in reader:
                raw_rows += 1
                timestamp_text = row["created_at"].strip()
                # Some files append daily fish-growth records without sensor readings.
                # Never invent an hour for a date-only record.
                if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", timestamp_text):
                    if any((row[column] or "").strip() for column in KAGGLE_COLUMNS.values()):
                        raise ValueError("Date-only Kaggle row unexpectedly has sensor values")
                    excluded_date_only += 1
                    continue
                second = parse_clock(timestamp_text, "kaggle")
                # A reading exactly at the interval boundary belongs to the completed interval.
                bucket_end = ((second - 1) // 300 + 1) * 300
                for parameter, column in KAGGLE_COLUMNS.items():
                    value = parse_measurement(row[column], parameter)
                    if value is None:
                        bad[parameter] += 1
                        continue
                    observations[parameter][bucket_end].append(value)
    return (
        {p: {ts: statistics.median(v) for ts, v in rows.items()} for p, rows in observations.items()},
        {
            "rawRows": raw_rows,
            "excludedDateOnlyGrowthRows": excluded_date_only,
            "invalidOrMissingByParameter": bad,
            "aggregation": "median_per_completed_5min_bucket",
            "sourceTime": "CET/CEST label as printed; no UTC assertion",
            "doUnit": "UNVERIFIED: source header is Dissolved Oxygen(g/ml)",
        },
    )


def build_windows(values: dict[int, float], step_seconds: int, history_points: int = HISTORY_POINTS) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Forecast the measurement exactly 60 minutes after the final input window."""
    if history_points != HISTORY_POINTS:
        raise ValueError("Changing history_points requires a new feature schema")
    samples = []
    labels = []
    origins = []
    targets = []
    for origin in sorted(values):
        history = [values.get(origin - step_seconds * offset) for offset in range(history_points)]
        target = origin + HORIZON_SECONDS
        if any(value is None for value in history) or target not in values:
            continue
        samples.append(feature_vector(history, from_epoch(origin)))
        labels.append(values[target])
        origins.append(origin)
        targets.append(target)
    return (
        np.asarray(samples, dtype=float).reshape(-1, FEATURE_COUNT),
        np.asarray(labels, dtype=float),
        np.asarray(origins, dtype=np.int64),
        np.asarray(targets, dtype=np.int64),
    )


def purged_split(origins: np.ndarray, targets: np.ndarray) -> dict[str, np.ndarray]:
    """No training target can overlap the next split's first feature timestamp."""
    count = len(origins)
    if count < 100:
        raise ValueError("At least 100 usable chronological windows are required")
    train_end = int(count * 0.65)
    val_end = int(count * 0.80)
    train = np.where(targets[:train_end] < origins[train_end])[0]
    val = np.where(targets[train_end:val_end] < origins[val_end])[0] + train_end
    test = np.arange(val_end, count)
    if min(len(train), len(val), len(test)) < 20:
        raise ValueError("Not enough samples after boundary purging")
    return {"train": train, "validation": val, "test": test}


def scores(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float]:
    return {
        "mae": float(mean_absolute_error(actual, predicted)),
        "rmse": float(np.sqrt(mean_squared_error(actual, predicted))),
    }


def experiment(values: dict[str, dict[int, float]], step_seconds: int, dataset_name: str, stats: dict, save_models: Path | None = None) -> dict:
    report: dict = {
        "dataset": dataset_name,
        "runtime": {"python": sys.version.split()[0], "numpy": np.__version__, "scikitLearn": sklearn.__version__},
        "horizonMinutes": 60,
        "split": "65% train, 15% validation, 20% test; chronological; 60-minute purge at boundaries",
        "features": "6 historical observations, latest delta, historical mean/std, sin/cos hour",
        "model": {"type": "RandomForestRegressor", "nEstimators": 80, "maxDepth": 12, "minSamplesLeaf": 3, "randomState": 42},
        "sourceAudit": stats,
        "results": {},
        "salinity": {"status": "unavailable", "reason": "No eligible salinity series evaluated"},
        "deploymentStatus": "research_only_not_integrated",
    }
    for parameter in FORECAST_PARAMETERS:
        series = values.get(parameter, {})
        x, y, origins, targets = build_windows(series, step_seconds)
        details: dict = {"observations": len(series), "usableWindows": len(y)}
        if parameter == "DO" and dataset_name.startswith("kaggle"):
            details["unitWarning"] = "DO column labeled g/ml, physical unit NOT verified; metrics are source-scale only"
        try:
            split = purged_split(origins, targets)
        except ValueError as error:
            details.update({"status": "unavailable", "reason": str(error)})
            report["results"][parameter] = details
            continue
        train = split["train"]
        validation = split["validation"]
        test = split["test"]
        model = RandomForestRegressor(
            n_estimators=80, max_depth=12, min_samples_leaf=3, random_state=42, n_jobs=-1
        )
        model.fit(x[train], y[train])
        val_baseline = scores(y[validation], x[validation, 0])
        val_forest = scores(y[validation], model.predict(x[validation]))
        test_baseline = scores(y[test], x[test, 0])
        test_forest = scores(y[test], model.predict(x[test]))
        details.update({
            "status": "evaluated_not_deployed",
            "samples": {name: int(len(indices)) for name, indices in split.items()},
            "firstTestOrigin": (EPOCH + timedelta(seconds=int(origins[test[0]]))).isoformat(),
            "validation": {"persistence": val_baseline, "randomForest": val_forest},
            "test": {"persistence": test_baseline, "randomForest": test_forest},
            "testMaeImprovementPercent": float(100 * (test_baseline["mae"] - test_forest["mae"]) / test_baseline["mae"]) if test_baseline["mae"] else None,
            "betterOnValidation": val_forest["mae"] < val_baseline["mae"],
        })
        if save_models is not None:
            import joblib

            save_models.mkdir(parents=True, exist_ok=True)
            artifact = save_models / f"{dataset_name}_{parameter.lower()}.joblib"
            joblib.dump({"model": model, "parameterCode": parameter, "horizonMinutes": 60, "stepSeconds": step_seconds, "inputFeatures": int(x.shape[1]), "status": "research_only"}, artifact)
            details["artifact"] = str(artifact)
        report["results"][parameter] = details
    report["salinity"] = {
        "status": report["results"]["SALINITY"]["status"],
        "reason": report["results"]["SALINITY"].get("reason"),
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Nitrá 60-minute forecasting evaluation")
    parser.add_argument("--dataset", choices=["monteria", "kaggle"], required=True)
    parser.add_argument("--input", type=Path, required=True, help="Normalized Montería CSV or Kaggle ZIP")
    parser.add_argument("--pond-file", default="IoTPond3.csv", help="Kaggle ZIP member")
    parser.add_argument("--output", type=Path, required=True, help="JSON results file")
    parser.add_argument("--save-models", action="store_true", help="Save research-only joblib models")
    args = parser.parse_args()
    if args.dataset == "monteria":
        values, stats = load_monteria(args.input)
        step = 3600
        label = "monteria_hourly"
    else:
        values, stats = load_kaggle(args.input, args.pond_file)
        step = 300
        label = "kaggle_" + Path(args.pond_file).stem.lower()
    report = experiment(
        values, step, label, stats, args.output.parent / "models" if args.save_models else None
    )
    hasher = hashlib.sha256()
    with args.input.open("rb") as data_file:
        for chunk in iter(lambda: data_file.read(1024 * 1024), b""):
            hasher.update(chunk)
    report["sourceSha256"] = hasher.hexdigest()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for parameter, row in report["results"].items():
        if row["status"] == "unavailable":
            print(f"{parameter}: unavailable ({row['reason']})")
        else:
            b = row["test"]["persistence"]
            rf = row["test"]["randomForest"]
            print(f"{parameter}: test MAE persistence={b['mae']:.4f}, RF={rf['mae']:.4f}; RMSE persistence={b['rmse']:.4f}, RF={rf['rmse']:.4f}")
    print(f"Results: {args.output}")
    print("WARNING: exploratory results; no trained model has been validated for deployment")


if __name__ == "__main__":
    main()
