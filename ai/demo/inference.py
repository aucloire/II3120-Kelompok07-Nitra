"""Run a trusted local synthetic parameter model without backend writes or actuator actions."""

import argparse
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import joblib
import numpy as np
import sklearn
from sklearn.ensemble import RandomForestRegressor
from sklearn.pipeline import Pipeline

from ai.demo import auxiliary
from ai.demo.features import (
    FEATURE_NAMES, FEATURE_VERSION, HISTORY_POINTS, HORIZON_MINUTES, INTERVAL_MINUTES,
    feature_vector,
)
from ai.demo.generate_data import GENERATOR_VERSION
from ai.demo.train import DEFAULT_MODEL, SCHEMA, sha256

POND_ID = "P-HYBRID"
SOURCE_ID = "SIM-DO-001"
DEMO_SOURCES = {POND_ID: SOURCE_ID, "P001": "SIM-DEMO-001"}
CADENCE_TOLERANCE_SECONDS = 30
MAX_AGE_MINUTES = 5


class ForecastUnavailable(ValueError):
    """Input history or local artifact does not meet the demonstration contract."""


def utc_timestamp(value: str) -> datetime:
    if not isinstance(value, str):
        raise ForecastUnavailable("recordedAt must be an ISO timestamp with an offset")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ForecastUnavailable("Invalid ISO timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ForecastUnavailable("Timezone offset is required")
    return parsed.astimezone(timezone.utc)


def load_model(model_dir: Path, *, trusted_local_artifacts: bool = False, parameter_code: str = "DO"):
    if parameter_code not in auxiliary.UNITS:
        raise ForecastUnavailable("Unsupported demonstration parameter")
    if not trusted_local_artifacts:
        raise ForecastUnavailable("Only explicitly trusted, self-trained local artifacts may be loaded")
    try:
        path = model_dir / "manifest.json"
        if path.stat().st_size > 100_000:
            raise ForecastUnavailable("Manifest is too large")
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise ForecastUnavailable("Invalid manifest")
        expected = {
            "schemaVersion": SCHEMA if parameter_code == "DO" else auxiliary.SCHEMA,
            "parameterCode": parameter_code, "unit": auxiliary.UNITS[parameter_code],
            "scope": "synthetic_demonstration_only",
            "generatorVersion": GENERATOR_VERSION if parameter_code == "DO" else auxiliary.GENERATOR_VERSION,
            "featureVersion": FEATURE_VERSION if parameter_code == "DO" else auxiliary.FEATURE_VERSION,
            "featureNames": list(FEATURE_NAMES),
            "historyPoints": HISTORY_POINTS, "intervalMinutes": INTERVAL_MINUTES,
            "horizonMinutes": HORIZON_MINUTES, "predictionKind": "delta_from_latest",
            "artifactFile": "model.joblib", "scikitLearnVersion": sklearn.__version__,
            "numpyVersion": np.__version__,
        }
        if any(manifest.get(key) != value for key, value in expected.items()):
            raise ForecastUnavailable("Model manifest is incompatible with the synthetic parameter contract")
        if manifest.get("deploymentEligible") is not False:
            raise ForecastUnavailable("Model must be demonstration-only")
        evaluation = manifest.get("evaluation")
        if not isinstance(evaluation, dict):
            raise ForecastUnavailable("Missing evaluation metadata")
        winner = evaluation.get("selectedModel")
        if winner not in ("ridge", "random_forest"):
            raise ForecastUnavailable("Unsupported model family")
        if manifest.get("modelVersion") != f"demo-{parameter_code.lower()}-{winner.replace('_', '-')}-v1":
            raise ForecastUnavailable("Invalid model version")
        for key in ("artifactSha256", "datasetSha256"):
            if not isinstance(manifest.get(key), str) or not re.fullmatch(r"[0-9a-f]{64}", manifest[key]):
                raise ForecastUnavailable("Invalid manifest checksum")
        artifact = model_dir / "model.joblib"
        if sha256(artifact) != manifest["artifactSha256"]:
            raise ForecastUnavailable("Model artifact checksum mismatch")
        # A checksum checks integrity, not trust. joblib can execute code on load.
        model = joblib.load(artifact)
        expected_type = Pipeline if winner == "ridge" else RandomForestRegressor
        if not isinstance(model, expected_type) or model.n_features_in_ != len(FEATURE_NAMES):
            raise ForecastUnavailable("Model does not match its declared feature contract")
    except ForecastUnavailable:
        raise
    except Exception as exc:
        raise ForecastUnavailable("Missing, unreadable or invalid local model artifact") from exc
    return model, manifest


def validate_history(history: dict, now: datetime, parameter_code: str = "DO") -> tuple[list[float], datetime, str]:
    if parameter_code not in auxiliary.UNITS:
        raise ForecastUnavailable("Unsupported demonstration parameter")
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ForecastUnavailable("Inference time must be timezone-aware")
    now = now.astimezone(timezone.utc)
    if not isinstance(history, dict) or not isinstance(history.get("pondId"), str):
        raise ForecastUnavailable("A supported demonstration pond is required")
    source_id = DEMO_SOURCES.get(history["pondId"])
    if source_id is None or (parameter_code != "DO" and history["pondId"] != "P001"):
        raise ForecastUnavailable("Model is restricted to the registered demonstration ponds")
    rows = history.get("readings")
    if not isinstance(rows, list) or len(rows) != HISTORY_POINTS:
        raise ForecastUnavailable(f"Exactly {HISTORY_POINTS} history readings are required")
    ids, stamps, values = set(), [], []
    for row in rows:
        if not isinstance(row, dict) or any(row.get(k) != v for k, v in {
            "parameterCode": parameter_code, "unit": auxiliary.UNITS[parameter_code], "sourceType": "simulation",
            "sourceIdentifier": source_id, "deviceId": None, "validationStatus": "valid",
        }.items()):
            raise ForecastUnavailable("History source, parameter, unit or validation status is incompatible")
        if "deviceId" not in row or "unit" not in row:
            raise ForecastUnavailable("Device provenance must be explicit")
        rid = row.get("readingId")
        if not isinstance(rid, str) or not rid.strip() or rid in ids:
            raise ForecastUnavailable("Missing or duplicate reading identity")
        ids.add(rid)
        stamp = utc_timestamp(row.get("recordedAt"))
        if stamp > now:
            raise ForecastUnavailable("History contains a future timestamp")
        stamps.append(stamp)
        try:
            values.append(auxiliary.check_parameter_value(parameter_code, row.get("value")))
        except ValueError as exc:
            raise ForecastUnavailable(str(exc)) from exc
    for older, newer in zip(stamps, stamps[1:]):
        gap = (newer - older).total_seconds()
        if abs(gap - INTERVAL_MINUTES * 60) > CADENCE_TOLERANCE_SECONDS:
            raise ForecastUnavailable("History is not ordered at the nominal five-minute cadence")
    # Bound total drift as well as adjacent differences.
    for i, stamp in enumerate(stamps):
        expected = stamps[-1] - timedelta(minutes=INTERVAL_MINUTES * (HISTORY_POINTS - 1 - i))
        if abs((stamp - expected).total_seconds()) > CADENCE_TOLERANCE_SECONDS:
            raise ForecastUnavailable("History drifts from the nominal five-minute grid")
    if now - stamps[-1] > timedelta(minutes=MAX_AGE_MINUTES):
        raise ForecastUnavailable("Latest history is stale")
    return values, stamps[-1], rows[-1]["readingId"]


def predict(history: dict, model_dir: Path, *, trusted_local_artifacts=False, now=None,
            parameter_code: str = "DO") -> dict:
    now = datetime.now(timezone.utc) if now is None else now
    values, origin, reading_id = validate_history(history, now, parameter_code)
    model, manifest = load_model(model_dir, trusted_local_artifacts=trusted_local_artifacts,
                                 parameter_code=parameter_code)
    try:
        delta = float(model.predict(np.asarray([feature_vector(values)], dtype=float))[0])
        value = auxiliary.check_parameter_value(parameter_code, values[-1] + delta)
    except (ValueError, TypeError, IndexError, OverflowError) as exc:
        raise ForecastUnavailable("Model produced an invalid prediction") from exc
    return {
        "status": "demonstration_forecast", "pondId": history["pondId"], "parameterCode": parameter_code,
        "predictedValue": round(value, 3), "unit": auxiliary.UNITS[parameter_code], "sourceType": "simulation",
        "sourceIdentifier": DEMO_SOURCES[history["pondId"]], "sourceReadingId": reading_id,
        "asOf": origin.isoformat(), "inferredAt": now.astimezone(timezone.utc).isoformat(),
        "targetAt": (origin + timedelta(minutes=HORIZON_MINUTES)).isoformat(),
        "horizonMinutes": HORIZON_MINUTES, "modelVersion": manifest["modelVersion"],
        "modelArtifactSha256": manifest["artifactSha256"],
        "scope": "synthetic_demonstration_only", "deploymentEligible": False,
        "writesPerformed": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", required=True, type=Path)
    parser.add_argument("--parameter", choices=tuple(auxiliary.UNITS), default="DO")
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--trusted-local-artifacts", action="store_true")
    clock = parser.add_mutually_exclusive_group()
    clock.add_argument("--as-of", help="Offline replay evaluation time, ISO timestamp with offset")
    clock.add_argument("--as-of-latest", action="store_true",
                       help="Offline replay only: evaluate at the latest history timestamp")
    args = parser.parse_args()
    try:
        history = json.loads(args.history.read_text(encoding="utf-8"))
        if args.as_of_latest:
            try:
                now = utc_timestamp(history["readings"][-1]["recordedAt"])
            except (KeyError, IndexError, TypeError) as exc:
                raise ForecastUnavailable("Offline replay requires a final history timestamp") from exc
        else:
            now = utc_timestamp(args.as_of) if args.as_of else None
        model_dir = args.model_dir or (DEFAULT_MODEL if args.parameter == "DO" else auxiliary.DEFAULT_ROOT / args.parameter.lower())
        result = predict(history, model_dir, trusted_local_artifacts=args.trusted_local_artifacts,
                         now=now, parameter_code=args.parameter)
    except (OSError, ValueError) as exc:
        parser.error(f"Forecast unavailable: {exc}")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
