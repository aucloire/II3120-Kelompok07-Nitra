"""Export auditable, research-only Montería models; no backend activation."""

import argparse
import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.ensemble import RandomForestRegressor

from ai.forecasting.experiment import (
    FORECAST_PARAMETERS,
    build_windows,
    load_monteria,
    purged_split,
    scores,
)
from ai.forecasting.features import FEATURE_COUNT, FEATURE_SCHEMA_VERSION, from_epoch

MODEL_KWARGS = {
    "n_estimators": 80,
    "max_depth": 12,
    "min_samples_leaf": 3,
    "random_state": 42,
    "n_jobs": 1,
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def time_label(seconds: int) -> str:
    return from_epoch(seconds).isoformat(timespec="seconds")


def evaluate_segments(y: np.ndarray, predictions: np.ndarray, baseline: np.ndarray) -> list[dict]:
    """Diagnostic slices only: never select models using test results."""
    result = []
    for i, indices in enumerate(np.array_split(np.arange(len(y)), 3), start=1):
        result.append(
            {
                "segment": i,
                "samples": len(indices),
                "persistence": scores(y[indices], baseline[indices]),
                "randomForest": scores(y[indices], predictions[indices]),
            }
        )
    return result


def export_models(source: Path, output_dir: Path) -> dict:
    """Select using validation only; report untouched test metrics afterward."""
    observations, audit = load_monteria(source)
    report = {
        "source": "Monteria_Aquaculture_Data.xlsx / Hourly Data / normalized CSV",
        "sourceSha256": sha256(source),
        "sourceAudit": audit,
        "horizonMinutes": 60,
        "sourceTimestampSemantics": "local_unspecified_no_verified_utc_offset",
        "selectionRule": "RF validation MAE must be lower than persistence validation MAE",
        "deploymentStatus": "research_only_not_integrated",
        "validationLimitations": [
            "Unknown historical UTC offset and sensor calibration",
            "No held-out pond/location or live device generalization test",
            "Source data must not be presented as Nitrá IoT readings",
        ],
        "models": {},
        "parameterAvailability": {},
        "salinity": {"status": "unavailable", "reason": "No eligible salinity series evaluated"},
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    for parameter in FORECAST_PARAMETERS:
        series = observations.get(parameter, {})
        x, y, origins, targets = build_windows(series, 3600)
        try:
            split = purged_split(origins, targets)
        except ValueError as error:
            report["parameterAvailability"][parameter] = {
                "status": "unavailable",
                "deploymentEligible": False,
                "observations": len(series),
                "usableWindows": len(y),
                "reason": str(error),
            }
            continue
        train, validation, test = (split[k] for k in ("train", "validation", "test"))
        model = RandomForestRegressor(**MODEL_KWARGS)
        model.fit(x[train], y[train])
        validation_persistence = scores(y[validation], x[validation, 0])
        validation_rf = scores(y[validation], model.predict(x[validation]))
        test_predictions = model.predict(x[test])
        test_persistence = scores(y[test], x[test, 0])
        test_rf = scores(y[test], test_predictions)
        selected = validation_rf["mae"] < validation_persistence["mae"]
        model_version = (
            f"monteria-{parameter.lower()}-rf60-"
            f"{report['sourceSha256'][:8]}-research-v1"
        )
        entry = {
            "parameterCode": parameter,
            "modelVersion": model_version,
            "status": "research_selected" if selected else "research_rejected",
            "deploymentEligible": False,
            "featureSchemaVersion": FEATURE_SCHEMA_VERSION,
            "featureCount": FEATURE_COUNT,
            "historyPoints": 6,
            "historyIntervalMinutes": 60,
            "horizonMinutes": 60,
            "trainedOn": {
                "samples": len(train),
                "firstOriginSourceLocal": time_label(origins[train[0]]),
                "lastLabelSourceLocal": time_label(targets[train[-1]]),
            },
            "samples": {name: len(indices) for name, indices in split.items()},
            "validation": {"persistence": validation_persistence, "randomForest": validation_rf},
            "test": {"persistence": test_persistence, "randomForest": test_rf},
            "testByChronologicalThird": evaluate_segments(
                y[test], test_predictions, x[test, 0]
            ),
            "sourceSha256": report["sourceSha256"],
            "sourceTimestampSemantics": report["sourceTimestampSemantics"],
            "dataUnitVerifiedForBackend": False,
            "scikitLearnVersion": sklearn.__version__,
        }
        if selected:
            artifact = output_dir / f"{model_version}.joblib"
            joblib.dump(
                {
                    "model": model,
                    "parameterCode": parameter,
                    "modelVersion": model_version,
                    "featureSchemaVersion": FEATURE_SCHEMA_VERSION,
                    "status": "research_only",
                },
                artifact,
                compress=3,
            )
            entry["artifactFile"] = artifact.name
            entry["artifactSha256"] = sha256(artifact)
        report["models"][parameter] = entry
        report["parameterAvailability"][parameter] = {
            "status": entry["status"],
            "deploymentEligible": False,
            "observations": len(series),
            "usableWindows": len(y),
        }
    report["salinity"] = {
        "status": report["parameterAvailability"]["SALINITY"]["status"],
        "reason": report["parameterAvailability"]["SALINITY"].get("reason"),
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Export Nitrá research-only Montería artifacts")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    report = export_models(args.input, args.output_dir)
    for parameter, data in report["models"].items():
        if data["status"] == "unavailable":
            print(f"{parameter}: unavailable; {data['reason']}")
            continue
        print(
            f"{parameter}: {data['status']}; validation MAE "
            f"RF={data['validation']['randomForest']['mae']:.4f}, "
            f"persistence={data['validation']['persistence']['mae']:.4f}; "
            f"test MAE RF={data['test']['randomForest']['mae']:.4f}"
        )
    print(f"Research artifacts: {args.output_dir}")
    print("NOT FOR LIVE INFERENCE: source time zone, units and external validity unresolved")


if __name__ == "__main__":
    main()
