"""Nitrá read-only AI shadow diagnostics and opt-in historical research replay.

Telemetry mode never loads .joblib or emits a numeric forecast. Replay mode only
loads explicitly trusted, locally generated Montería research artifacts after a
byte-for-byte CSV checksum check. Neither mode writes to the Nitrá API/database.
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from ai.forecasting.features import FEATURE_COUNT, FEATURE_SCHEMA_VERSION
from iot.telemetry_preflight import (
    PARAMETERS,
    TOKEN_ENV,
    PreflightError,
    run_preflight,
)

MODEL_PARAMETERS = ("DO", "PH", "TEMPERATURE")
MANIFEST_LIMIT_BYTES = 1024 * 1024


class ShadowError(ValueError):
    """Expected safe-to-print failure without credentials or response bodies."""


def read_manifest(model_dir: Path) -> dict | None:
    """Read only JSON metadata; NEVER unpickle a model from telemetry mode."""
    path = model_dir / "manifest.json"
    if not path.is_file():
        return None
    try:
        if path.stat().st_size > MANIFEST_LIMIT_BYTES:
            raise ShadowError("Research manifest is too large")
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ShadowError("Research manifest is unreadable or invalid") from exc
    if not isinstance(document, dict) or not isinstance(document.get("models"), dict):
        raise ShadowError("Research manifest has an invalid structure")
    return document


def _model_version(entry: dict) -> str | None:
    value = entry.get("modelVersion")
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", value):
        return value
    return None


def _artifact_reasons(model_dir: Path, entry: dict) -> set[str]:
    """Verify file integrity without loading a pickle-based artifact."""
    from ai.forecasting.export_research import sha256

    name = entry.get("artifactFile")
    version = _model_version(entry)
    expected_hash = entry.get("artifactSha256")
    if (
        not isinstance(name, str)
        or not version
        or name != f"{version}.joblib"
        or Path(name).name != name
        or not isinstance(expected_hash, str)
        or not re.fullmatch(r"[0-9a-f]{64}", expected_hash)
    ):
        return {"ARTIFACT_METADATA_INVALID"}
    path = model_dir / name
    if not path.is_file():
        return {"RESEARCH_ARTIFACT_MISSING"}
    try:
        if sha256(path) != expected_hash:
            return {"RESEARCH_ARTIFACT_CHECKSUM_MISMATCH"}
    except OSError:
        return {"RESEARCH_ARTIFACT_UNREADABLE"}
    return set()


def evaluate_compatibility(
    manifest: dict | None, model_dir: Path, parameter: str,
    quality: dict, interval_minutes: int,
) -> dict:
    """Inspect a research model versus UTC telemetry; never approve deployment."""
    if parameter not in PARAMETERS:
        raise ValueError("Unsupported parameter")
    if interval_minutes not in (5, 60):
        raise ValueError("Unsupported telemetry interval")
    reasons = {"NO_APPROVED_OPERATIONAL_MODEL", "PHYSICAL_PROVENANCE_UNVERIFIED"}
    version = None
    if quality.get("inputStatus") != "ready":
        reasons.add("INPUT_QUALITY_NOT_READY")
    if parameter == "SALINITY":
        reasons.add("NO_RESEARCH_MODEL_FOR_PARAMETER")
    elif manifest is None:
        reasons.add("RESEARCH_MANIFEST_MISSING")
    else:
        entry = manifest.get("models", {}).get(parameter)
        if not isinstance(entry, dict):
            reasons.add("NO_RESEARCH_MODEL_FOR_PARAMETER")
        else:
            version = _model_version(entry)
            if not version or entry.get("parameterCode") != parameter:
                reasons.add("MODEL_METADATA_INVALID")
            if manifest.get("deploymentStatus") != "research_only_not_integrated":
                reasons.add("MODEL_MANIFEST_STATUS_INVALID")
            if entry.get("deploymentEligible") is not False or entry.get("status") != "research_selected":
                reasons.add("MODEL_NOT_APPROVED")
            if (
                entry.get("featureSchemaVersion") != FEATURE_SCHEMA_VERSION
                or entry.get("featureCount") != FEATURE_COUNT
                or entry.get("historyPoints") != 6
                or entry.get("horizonMinutes") != 60
            ):
                reasons.add("FEATURE_SCHEMA_INCOMPATIBLE")
            if entry.get("historyIntervalMinutes") != interval_minutes:
                reasons.add("SAMPLING_INTERVAL_MISMATCH")
            if entry.get("sourceTimestampSemantics") != "utc_verified":
                reasons.add("TIME_BASIS_INCOMPATIBLE")
            if entry.get("dataUnitVerifiedForBackend") is not True:
                reasons.add("MODEL_UNIT_UNVERIFIED")
            # A matching header/unit alone never proves domain or calibration compatibility.
            reasons.add("SOURCE_DOMAIN_UNVERIFIED")
            reasons.add("RESEARCH_MODEL_ONLY")
            reasons.update(_artifact_reasons(model_dir, entry))
    return {
        "parameterCode": parameter,
        "inputStatus": quality.get("inputStatus", "unavailable"),
        "modelCompatibility": "incompatible",
        "modelVersion": version,
        "reasonCodes": sorted(reasons),
        "shadowPrediction": None,
        "predictionStatus": "unavailable",
        "researchOnly": True,
        "deploymentEligible": False,
    }


def run_telemetry(
    *, base_url: str, pond_id: str, parameters: tuple[str, ...],
    token: str, model_dir: Path, interval_minutes: int = 5,
    max_age_minutes: int = 15, expected_source_type: str | None = None,
    expected_source_id: str | None = None, timeout_seconds: float = 5.0,
    as_of: datetime | None = None, client_factory=None,
) -> dict:
    """One authenticated read-only preflight followed by model metadata checks."""
    kwargs = dict(
        base_url=base_url, pond_id=pond_id, parameters=parameters, token=token,
        interval_minutes=interval_minutes, max_age_minutes=max_age_minutes,
        expected_source_type=expected_source_type, expected_source_id=expected_source_id,
        timeout_seconds=timeout_seconds, as_of=as_of,
    )
    if client_factory is not None:
        kwargs["client_factory"] = client_factory
    # No HTTP request is made if the caller has no token; no POST is ever made.
    preflight = run_preflight(**kwargs)
    manifest = read_manifest(model_dir)
    results = {
        p: evaluate_compatibility(manifest, model_dir, p, preflight["parameters"][p], interval_minutes)
        for p in parameters
    }
    return {
        "schemaVersion": "nitra-shadow-compatibility-v1",
        "mode": "telemetry",
        "pondId": pond_id,
        "evaluatedAt": preflight["evaluatedAt"],
        "horizonMinutes": 60,
        "parameters": results,
        "telemetryQuality": preflight["parameters"],
        "predictionStatus": "unavailable",
        "researchOnly": True,
        "deploymentEligible": False,
        "writesPerformed": False,
    }


def run_replay(
    *, source: Path, model_dir: Path, parameter: str, as_of: str,
    trusted_local_artifacts: bool = False,
) -> dict:
    """Opt-in offline Montería replay only, never accepting live/UTC telemetry."""
    from ai.forecasting.experiment import load_monteria, parse_clock
    from ai.forecasting.export_research import sha256
    from ai.forecasting.features import from_epoch
    from ai.forecasting.inference import InferenceUnavailable, parse_source_local, predict_research

    if not trusted_local_artifacts:
        raise ShadowError("Replay requires --trusted-local-artifacts (locally generated .joblib only)")
    if parameter not in MODEL_PARAMETERS:
        raise ShadowError("No research model available for this parameter")
    manifest = read_manifest(model_dir)
    if manifest is None:
        raise ShadowError("Research manifest is missing")
    entry = manifest.get("models", {}).get(parameter)
    if (
        not isinstance(entry, dict)
        or manifest.get("deploymentStatus") != "research_only_not_integrated"
        or entry.get("deploymentEligible") is not False
        or entry.get("status") != "research_selected"
        or entry.get("parameterCode") != parameter
        or entry.get("sourceTimestampSemantics") != "local_unspecified_no_verified_utc_offset"
        or entry.get("featureSchemaVersion") != FEATURE_SCHEMA_VERSION
        or entry.get("featureCount") != FEATURE_COUNT
        or entry.get("historyIntervalMinutes") != 60
        or entry.get("historyPoints") != 6
        or entry.get("horizonMinutes") != 60
    ):
        raise ShadowError("Research manifest is incompatible with offline Montería replay")
    actual_hash = sha256(source)
    if actual_hash != manifest.get("sourceSha256") or actual_hash != entry.get("sourceSha256"):
        raise ShadowError("Normalized Montería CSV checksum does not match research manifest")
    try:
        stamp = parse_source_local(as_of)
        origin = parse_clock(stamp.isoformat(timespec="seconds"), "monteria")
        observations, _ = load_monteria(source)
        history = [
            {"timestamp": from_epoch(origin - offset * 3600).isoformat(timespec="seconds"),
             "value": observations[parameter].get(origin - offset * 3600)}
            for offset in reversed(range(6))
        ]
        if any(item["value"] is None for item in history):
            raise ShadowError("Historical replay has missing hourly observations")
        forecast = predict_research(model_dir, parameter, history, stamp.isoformat(timespec="seconds"))
    except (InferenceUnavailable, ValueError) as exc:
        raise ShadowError(f"Offline research replay unavailable: {exc}") from exc
    return {
        "schemaVersion": "nitra-shadow-compatibility-v1",
        "mode": "historical_replay",
        "source": "Monteria_normalized_hourly_CSV",
        "parameterCode": parameter,
        "modelCompatibility": "historical_source_only",
        "reasonCodes": ["SOURCE_UNIT_UNVERIFIED", "SOURCE_TIMEZONE_UNVERIFIED", "RESEARCH_MODEL_ONLY"],
        "shadowPrediction": {
            "predictedValueSourceScale": forecast["predictedValueSourceScale"],
            "asOfSourceLocal": forecast["asOfSourceLocal"],
            "targetAtSourceLocal": forecast["targetAtSourceLocal"],
            "modelVersion": forecast["modelVersion"],
        },
        "predictionStatus": "unavailable",  # Operational state, NOT the replay calculation.
        "researchOnly": True,
        "deploymentEligible": False,
        "writesPerformed": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Nitrá AI shadow diagnostics: never writes operational predictions")
    modes = parser.add_subparsers(dest="mode", required=True)
    live = modes.add_parser("telemetry", help="Read-only monitoring data/model compatibility (no numeric inference)")
    live.add_argument("--base-url", default="http://localhost:8002")
    live.add_argument("--pond-id", default="P001")
    live.add_argument("--parameter", choices=("ALL", *PARAMETERS), default="ALL")
    live.add_argument("--model-dir", type=Path, default=Path("ai/artifacts/forecasting/research-models"))
    live.add_argument("--interval-minutes", type=int, choices=(5, 60), default=5)
    live.add_argument("--max-age-minutes", type=int, default=15)
    live.add_argument("--expected-source-type", choices=("iot", "simulation", "manual"))
    live.add_argument("--expected-source-id")
    live.add_argument("--timeout-seconds", type=float, default=5.0)
    live.add_argument("--output", type=Path)
    replay = modes.add_parser("replay", help="Explicitly trusted, offline Montería research replay")
    replay.add_argument("--input", required=True, type=Path)
    replay.add_argument("--model-dir", required=True, type=Path)
    replay.add_argument("--parameter", required=True, choices=MODEL_PARAMETERS)
    replay.add_argument("--as-of", required=True, help="Source-local timestamp WITHOUT UTC offset")
    replay.add_argument("--trusted-local-artifacts", action="store_true")
    replay.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.mode == "telemetry":
            parameters = PARAMETERS if args.parameter == "ALL" else (args.parameter,)
            report = run_telemetry(
                base_url=args.base_url, pond_id=args.pond_id, parameters=parameters,
                token=os.getenv(TOKEN_ENV, ""), model_dir=args.model_dir,
                interval_minutes=args.interval_minutes, max_age_minutes=args.max_age_minutes,
                expected_source_type=args.expected_source_type,
                expected_source_id=args.expected_source_id, timeout_seconds=args.timeout_seconds,
            )
        else:
            report = run_replay(
                source=args.input, model_dir=args.model_dir, parameter=args.parameter,
                as_of=args.as_of, trusted_local_artifacts=args.trusted_local_artifacts,
            )
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"Research shadow report: {args.output}")
        else:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        print("SHADOW/RESEARCH ONLY: no live prediction, alert, database write, or aerator command")
        return 0
    except (ShadowError, PreflightError, ValueError, OSError) as exc:
        print(f"SHADOW UNAVAILABLE: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
