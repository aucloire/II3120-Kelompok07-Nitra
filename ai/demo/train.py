"""Select a DO demonstration model on independent synthetic validation scenarios."""

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from ai.demo.features import (
    FEATURE_NAMES, FEATURE_VERSION, HISTORY_POINTS, HORIZON_MINUTES, HORIZON_POINTS,
    INTERVAL_MINUTES, checked_value, feature_vector,
)
from ai.demo.generate_data import DEFAULT_DATA, FIELDS, GENERATOR_VERSION, POINTS, SPLIT_COUNTS, trajectory

DEFAULT_MODEL = Path("ai/artifacts/demo-do-model")
SCHEMA = "nitra-synthetic-do-model-v1"


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load_data(path: Path) -> dict[str, list[list[float]]]:
    """Accept only the reproducible generator's trajectories, never field datasets."""
    groups = defaultdict(list)
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError("Unexpected synthetic dataset columns")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError("Malformed synthetic row")
            split = row["split"]
            if split not in SPLIT_COUNTS:
                raise ValueError("Unknown split")
            key = (split, row["scenario_id"])
            if int(row["sample_index"]) != len(groups[key]):
                raise ValueError("Missing, duplicate or unordered samples")
            groups[key].append(checked_value(float(row["do_mg_l"])))
    result = {split: [] for split in SPLIT_COUNTS}
    expected = {(split, f"{split}-{i:03d}") for split, count in SPLIT_COUNTS.items() for i in range(count)}
    if set(groups) != expected:
        raise ValueError("Scenario IDs or splits do not match the generator")
    for split_index, (split, count) in enumerate(SPLIT_COUNTS.items()):
        for i in range(count):
            values = groups[(split, f"{split}-{i:03d}")]
            if len(values) != POINTS or values != trajectory(10000 * (split_index + 1) + i):
                raise ValueError("Dataset content does not match the synthetic generator")
            result[split].append(values)
    return result


def windows(scenarios: list[list[float]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    x, y, current = [], [], []
    for series in scenarios:
        for origin in range(HISTORY_POINTS - 1, len(series) - HORIZON_POINTS):
            x.append(feature_vector(series[origin-HISTORY_POINTS+1:origin+1]))
            y.append(series[origin + HORIZON_POINTS])
            current.append(series[origin])
    return np.asarray(x), np.asarray(y), np.asarray(current)


def candidates() -> dict:
    return {
        "ridge": make_pipeline(StandardScaler(), Ridge(alpha=10.0)),
        "random_forest": RandomForestRegressor(
            n_estimators=80, max_depth=12, min_samples_leaf=8, random_state=42, n_jobs=1,
        ),
    }


def metrics(actual: np.ndarray, predicted: np.ndarray) -> dict:
    if not np.isfinite(predicted).all():
        raise ValueError("Non-finite model output")
    errors = predicted - actual
    return {"mae": float(np.abs(errors).mean()), "rmse": float(np.sqrt(np.square(errors).mean()))}


def fit_and_evaluate(data: dict) -> tuple[object, dict]:
    """Select by validation MAE only, then refit and evaluate once on test scenarios."""
    xt, yt, ct = windows(data["train"])
    xv, yv, cv = windows(data["validation"])
    baseline = metrics(yv, cv)
    scores = {"persistence": baseline}
    for name, estimator in candidates().items():
        estimator.fit(xt, yt - ct)
        scores[name] = metrics(yv, cv + estimator.predict(xv))
    winner = min(candidates(), key=lambda name: (scores[name]["mae"], name))
    if scores[winner]["mae"] >= baseline["mae"]:
        raise ValueError("No learned model improves validation MAE over persistence")
    estimator = candidates()[winner]
    estimator.fit(np.concatenate((xt, xv)), np.concatenate((yt-ct, yv-cv)))
    xe, ye, ce = windows(data["test"])
    test = {"persistence": metrics(ye, ce), winner: metrics(ye, ce + estimator.predict(xe))}
    report = {
        "selectedModel": winner, "selectionMetric": "validation_mae", "validation": scores,
        "test": test, "testImprovementPercent": 100 * (1 - test[winner]["mae"] / test["persistence"]["mae"]),
        "scenarioCounts": {split: len(series) for split, series in data.items()},
        "windowCounts": {"train": len(yt), "validation": len(yv), "test": len(ye)},
    }
    return estimator, report


def train(dataset: Path, output: Path) -> dict:
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("Model output directory must be new or empty")
    data = load_data(dataset)
    model, report = fit_and_evaluate(data)
    output.mkdir(parents=True, exist_ok=True)
    version = f"demo-do-{report['selectedModel'].replace('_', '-')}-v1"
    artifact = output / "model.joblib"
    joblib.dump(model, artifact, compress=3)
    manifest = {
        "schemaVersion": SCHEMA, "modelVersion": version, "parameterCode": "DO", "unit": "mg/L",
        "scope": "synthetic_demonstration_only", "deploymentEligible": False,
        "generatorVersion": GENERATOR_VERSION, "datasetSha256": sha256(dataset),
        "featureVersion": FEATURE_VERSION, "featureNames": list(FEATURE_NAMES),
        "historyPoints": HISTORY_POINTS, "intervalMinutes": INTERVAL_MINUTES,
        "horizonMinutes": HORIZON_MINUTES, "predictionKind": "delta_from_latest",
        "artifactFile": artifact.name, "artifactSha256": sha256(artifact),
        "scikitLearnVersion": sklearn.__version__, "numpyVersion": np.__version__,
        "evaluation": report,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_MODEL)
    args = parser.parse_args()
    try:
        manifest = train(args.input, args.output_dir)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(manifest["evaluation"], indent=2))
    print(f"Model: {manifest['modelVersion']} | {args.output_dir}")
    print("SYNTHETIC DEMONSTRATION ONLY: not validated for physical ponds")


if __name__ == "__main__":
    main()
