"""Train independent pH and temperature models on deterministic artificial scenarios."""

import argparse
import json
import math
import random
from pathlib import Path

import joblib
import numpy as np
import sklearn

from ai.demo.features import (
    FEATURE_NAMES, HISTORY_POINTS, HORIZON_MINUTES, INTERVAL_MINUTES, checked_value,
)
from ai.demo.generate_data import POINTS, SPLIT_COUNTS
from ai.demo.train import fit_and_evaluate, sha256

AUX_CODES = ("PH", "TEMPERATURE")
UNITS = {"DO": "mg/L", "PH": None, "TEMPERATURE": "°C"}
SCHEMA = "nitra-synthetic-aux-model-v1"
FEATURE_VERSION = "demo-water-lags-v1"
GENERATOR_VERSION = "synthetic-aux-v1"
DEFAULT_ROOT = Path("ai/artifacts/demo-aux-models")


def check_parameter_value(code: str, value: float) -> float:
    if code not in UNITS:
        raise ValueError("Unsupported demonstration parameter")
    if code == "DO":
        return checked_value(value)
    try:
        result = checked_value(value)
    except ValueError as exc:
        raise ValueError(f"{code} is outside the supported synthetic feature range") from exc
    if code == "PH" and result > 14:
        raise ValueError("pH is outside the demonstration range")
    return result


def trajectory(code: str, seed: int) -> list[float]:
    if code not in AUX_CODES:
        raise ValueError("Unsupported auxiliary parameter")
    rng = random.Random(seed)
    low, high, amplitude, noise, rate_scale = (
        (6.2, 9.0, 0.15, 0.012, 0.025) if code == "PH"
        else (22.0, 34.0, 0.6, 0.045, 0.095)
    )
    level = rng.uniform(low + amplitude, high - amplitude)
    phase = rng.uniform(0, 2 * math.pi)
    remaining = 0
    rate = 0.0
    result = []
    for i in range(POINTS):
        if remaining == 0:
            rate = rate_scale * rng.choice([0, 0, -1, -0.5, 0.5, 1])
            remaining = rng.randint(36, 90)
        level += rate
        if level < low or level > high:
            level = min(high, max(low, level))
            rate = -rate
        remaining -= 1
        value = level + amplitude * math.sin(2 * math.pi * i / POINTS + phase)
        result.append(round(value + rng.gauss(0, noise), 3))
    return result


def dataset(code: str) -> dict:
    offset = {"PH": 100_000, "TEMPERATURE": 200_000}[code]
    return {
        split: [trajectory(code, offset + 10000 * (j + 1) + i) for i in range(count)]
        for j, (split, count) in enumerate(SPLIT_COUNTS.items())
    }


def train_parameter(code: str, output: Path) -> dict:
    if code not in AUX_CODES:
        raise ValueError("Unsupported auxiliary parameter")
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("Model output directory must be new or empty")
    data = dataset(code)
    model, report = fit_and_evaluate(data)
    output.mkdir(parents=True, exist_ok=True)
    data_file = output / "trajectories.json"
    data_file.write_text(json.dumps(data, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")
    artifact = output / "model.joblib"
    joblib.dump(model, artifact, compress=3)
    version = f"demo-{code.lower()}-{report['selectedModel'].replace('_', '-')}-v1"
    manifest = {
        "schemaVersion": SCHEMA, "modelVersion": version, "parameterCode": code,
        "unit": UNITS[code], "scope": "synthetic_demonstration_only", "deploymentEligible": False,
        "generatorVersion": GENERATOR_VERSION, "datasetSha256": sha256(data_file),
        "featureVersion": FEATURE_VERSION, "featureNames": list(FEATURE_NAMES),
        "historyPoints": HISTORY_POINTS, "intervalMinutes": INTERVAL_MINUTES,
        "horizonMinutes": HORIZON_MINUTES, "predictionKind": "delta_from_latest",
        "artifactFile": artifact.name, "artifactSha256": sha256(artifact),
        "scikitLearnVersion": sklearn.__version__, "numpyVersion": np.__version__,
        "evaluation": report,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parameter", choices=(*AUX_CODES, "all"), default="all")
    parser.add_argument("--output-root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args()
    codes = AUX_CODES if args.parameter == "all" else (args.parameter,)
    for code in codes:
        try:
            manifest = train_parameter(code, args.output_root / code.lower())
        except (OSError, ValueError) as exc:
            parser.error(f"{code}: {exc}")
        print(json.dumps({"parameterCode": code, **manifest["evaluation"]}, indent=2))
        print(f"SYNTHETIC DEMONSTRATION ONLY: {manifest['modelVersion']}")


if __name__ == "__main__":
    main()
