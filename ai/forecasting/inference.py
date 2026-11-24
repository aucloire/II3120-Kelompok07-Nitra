"""Safe offline replay of trusted research model artifacts; not a live service."""

import argparse
import json
import math
from datetime import datetime, timedelta
from pathlib import Path

import joblib
import sklearn

from ai.forecasting.experiment import PLAUSIBLE_RANGES, load_monteria, parse_clock
from ai.forecasting.export_research import sha256
from ai.forecasting.features import (
    FEATURE_COUNT,
    FEATURE_SCHEMA_VERSION,
    feature_vector,
    from_epoch,
)


class InferenceUnavailable(ValueError):
    """Input or model is not suitable for an honest prediction."""


def parse_source_local(value: str) -> datetime:
    try:
        result = datetime.fromisoformat(value)
    except ValueError as exc:
        raise InferenceUnavailable("Invalid source-local timestamp") from exc
    if result.tzinfo is not None or result.utcoffset() is not None:
        raise InferenceUnavailable(
            "This research artifact expects source-local timestamps without a UTC offset"
        )
    return result


def load_research_model(model_dir: Path, parameter: str):
    if parameter not in {"DO", "PH", "TEMPERATURE"}:
        raise InferenceUnavailable("No research model is available for this parameter")
    try:
        manifest = json.loads((model_dir / "manifest.json").read_text(encoding="utf-8"))
        entry = manifest["models"][parameter]
    except (OSError, KeyError, ValueError, TypeError) as exc:
        raise InferenceUnavailable("Research manifest is missing or invalid") from exc
    if (
        manifest.get("deploymentStatus") != "research_only_not_integrated"
        or entry.get("status") != "research_selected"
        or entry.get("deploymentEligible") is not False
        or entry.get("featureSchemaVersion") != FEATURE_SCHEMA_VERSION
        or entry.get("featureCount") != FEATURE_COUNT
        or entry.get("historyPoints") != 6
        or entry.get("historyIntervalMinutes") != 60
        or entry.get("horizonMinutes") != 60
        or entry.get("sourceTimestampSemantics") != "local_unspecified_no_verified_utc_offset"
        or entry.get("parameterCode") != parameter
        or entry.get("scikitLearnVersion") != sklearn.__version__
    ):
        raise InferenceUnavailable("Incompatible or nonresearch artifact")
    file_name = entry.get("artifactFile")
    if (
        not isinstance(file_name, str)
        or Path(file_name).name != file_name
        or file_name != f"{entry['modelVersion']}.joblib"
    ):
        raise InferenceUnavailable("Unexpected artifact filename")
    artifact = model_dir / file_name
    if not artifact.is_file() or sha256(artifact) != entry.get("artifactSha256"):
        raise InferenceUnavailable("Artifact missing or checksum mismatch")
    # joblib is pickle-based. Load ONLY self-generated files in a trusted directory.
    try:
        payload = joblib.load(artifact)
        if (
            payload["status"] != "research_only"
            or payload["parameterCode"] != parameter
            or payload["modelVersion"] != entry["modelVersion"]
            or payload["featureSchemaVersion"] != FEATURE_SCHEMA_VERSION
            or payload["model"].n_features_in_ != FEATURE_COUNT
        ):
            raise InferenceUnavailable("Artifact metadata does not match the manifest")
    except (OSError, KeyError, ValueError, TypeError, AttributeError) as exc:
        raise InferenceUnavailable("Invalid research model bundle") from exc
    return payload["model"], entry


def predict_research(
    model_dir: Path,
    parameter: str,
    history: list[dict],
    as_of_source_local: str,
    max_input_age_minutes: int = 60,
) -> dict:
    """Replay one 60-minute forecast using six exact hourly source-local inputs."""
    if not 1 <= max_input_age_minutes <= 60:
        raise InferenceUnavailable("max_input_age_minutes must be between 1 and 60")
    as_of = parse_source_local(as_of_source_local)
    if not isinstance(history, list) or len(history) != 6:
        raise InferenceUnavailable("Exactly six hourly observations are required")
    if parameter not in PLAUSIBLE_RANGES:
        raise InferenceUnavailable("Unsupported parameter")
    lower, upper = PLAUSIBLE_RANGES[parameter]
    processed = []
    for item in history:
        if not isinstance(item, dict) or "timestamp" not in item or "value" not in item:
            raise InferenceUnavailable("Expected timestamp and value in each observation")
        stamp = parse_source_local(item["timestamp"])
        raw = item["value"]
        if isinstance(raw, (bool, str)) or not isinstance(raw, (int, float)):
            raise InferenceUnavailable("Input values must be numeric, not coerced strings")
        value = float(raw)
        if not math.isfinite(value) or not lower <= value <= upper:
            raise InferenceUnavailable("Invalid or implausible historical value")
        processed.append((stamp, value))
    for old, new in zip(processed, processed[1:]):
        if new[0] - old[0] != timedelta(hours=1):
            raise InferenceUnavailable("Missing, duplicated or out-of-order hourly history")
    origin = processed[-1][0]
    age = as_of - origin
    if not timedelta(0) <= age <= timedelta(minutes=max_input_age_minutes):
        raise InferenceUnavailable("Latest history is stale or from the future")
    if origin.minute or origin.second or origin.microsecond:
        raise InferenceUnavailable("Hourly source readings must be on hour boundaries")
    model, metadata = load_research_model(model_dir, parameter)
    newest_first = [value for _, value in reversed(processed)]
    features = feature_vector(newest_first, origin)
    result = float(model.predict(features.reshape(1, -1))[0])
    if not math.isfinite(result) or not lower <= result <= upper:
        raise InferenceUnavailable("Model output is not physically plausible")
    return {
        "parameterCode": parameter,
        "predictedValueSourceScale": result,
        "asOfSourceLocal": origin.isoformat(timespec="seconds"),
        "targetAtSourceLocal": (origin + timedelta(hours=1)).isoformat(timespec="seconds"),
        "horizonMinutes": 60,
        "modelVersion": metadata["modelVersion"],
        "researchOnly": True,
        "deploymentEligible": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline research forecast, NOT live/backend API")
    parser.add_argument("--input", required=True, type=Path, help="Normalized Montería CSV")
    parser.add_argument("--model-dir", required=True, type=Path)
    parser.add_argument("--parameter", required=True, choices=["DO", "PH", "TEMPERATURE"])
    parser.add_argument("--as-of", required=True, help="Historical source-local time, e.g. 2024-05-24T20:00:00")
    args = parser.parse_args()
    observations, _ = load_monteria(args.input)
    when = parse_source_local(args.as_of)
    origin_second = parse_clock(when.isoformat(timespec="seconds"), "monteria")
    history = [
        {
            "timestamp": from_epoch(origin_second - 3600 * offset).isoformat(),
            "value": observations[args.parameter].get(origin_second - 3600 * offset),
        }
        for offset in reversed(range(6))
    ]
    if any(item["value"] is None for item in history):
        raise SystemExit("unavailable: missing historical reading, no gap filling performed")
    try:
        result = predict_research(args.model_dir, args.parameter, history, args.as_of)
    except InferenceUnavailable as exc:
        raise SystemExit(f"unavailable: {exc}") from exc
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print("RESEARCH ONLY: not a live Nitrá prediction or a verified physical unit")


if __name__ == "__main__":
    main()
