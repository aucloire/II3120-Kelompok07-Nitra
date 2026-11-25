"""Research-only, parameter-independent transfer evaluation across two ponds.

Model fitting and selection use the source pond only. The other pond's final
chronological holdout is used solely for reporting; it never changes selection.
No trained artifacts, risk classifications, or operational predictions are issued.
"""

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import sklearn
from sklearn.ensemble import RandomForestRegressor

from ai.forecasting.experiment import (
    FORECAST_PARAMETERS,
    build_windows,
    load_kaggle,
    load_monteria,
    purged_split,
    scores,
)
from ai.forecasting.features import FEATURE_SCHEMA_VERSION

HORIZON_MINUTES = 60
MIN_VALIDATION_IMPROVEMENT = 0.05
MODEL_SETTINGS = {
    "n_estimators": 80,
    "max_depth": 12,
    "min_samples_leaf": 3,
    "random_state": 42,
    "n_jobs": 1,
}


def _checksum(path: Path, member: str | None = None) -> str:
    """Hash the actual dataset, not merely the container ZIP file."""
    digest = hashlib.sha256()
    if member is None:
        handle = path.open("rb")
    else:
        with zipfile.ZipFile(path) as archive:
            if member not in archive.namelist():
                raise ValueError(f"Missing pond member: {member}")
            # Members are small research CSVs. Stream to avoid loading whole ZIP.
            with archive.open(member) as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
        return digest.hexdigest()
    with handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _duplicate_check(source: dict, target: dict) -> dict:
    """Reject strongly duplicated pond histories; this is not proof of independence."""
    shared_parameters = [
        code for code in FORECAST_PARAMETERS
        if source.get(code) and target.get(code)
    ]
    if len(shared_parameters) < 2:
        return {"sharedParameters": shared_parameters, "sharedTimestamps": 0,
                "identicalVectors": 0, "identicalFraction": None}
    shared_timestamps = set(source[shared_parameters[0]]) & set(target[shared_parameters[0]])
    for code in shared_parameters[1:]:
        shared_timestamps.intersection_update(source[code], target[code])
    identical = sum(
        all(source[code][stamp] == target[code][stamp] for code in shared_parameters)
        for stamp in shared_timestamps
    )
    fraction = identical / len(shared_timestamps) if shared_timestamps else None
    if len(shared_timestamps) >= 50 and fraction >= 0.95:
        raise ValueError("Pond histories appear duplicated; independent transfer cannot be claimed")
    return {
        "sharedParameters": shared_parameters,
        "sharedTimestamps": len(shared_timestamps),
        "identicalVectors": identical,
        "identicalFraction": fraction,
    }


def _windows(observations: dict[int, float], step_seconds: int) -> dict:
    x, y, origins, targets = build_windows(observations, step_seconds)
    try:
        split = purged_split(origins, targets)
    except ValueError as exc:
        return {"status": "unavailable", "reason": str(exc), "samples": len(y)}
    return {"status": "ready", "x": x, "y": y, "origins": origins,
            "targets": targets, "split": split, "samples": len(y)}


def _choose(validation: dict, minimum_improvement: float) -> tuple[str, float | None]:
    baseline_mae = validation["persistence"]["mae"]
    model_mae = validation["randomForest"]["mae"]
    if baseline_mae == 0:
        return "persistence", None
    improvement = (baseline_mae - model_mae) / baseline_mae
    return ("randomForest" if improvement >= minimum_improvement else "persistence", improvement)


def evaluate_transfer(
    source: dict[str, dict[int, float]],
    target: dict[str, dict[int, float]],
    *,
    source_id: str,
    target_id: str,
    step_seconds: int,
    source_audit: dict | None = None,
    target_audit: dict | None = None,
    minimum_improvement: float = MIN_VALIDATION_IMPROVEMENT,
) -> dict:
    """Train on source train, select on source validation, score target holdout.

    Each parameter has independent eligibility; absent or insufficient salinity
    must not prevent honest evaluation of the other parameters.
    """
    if not source_id.strip() or not target_id.strip() or source_id == target_id:
        raise ValueError("Source and target must identify distinct ponds")
    if step_seconds not in (300, 3600):
        raise ValueError("Only five-minute and hourly histories are supported")
    if not 0 < minimum_improvement < 1:
        raise ValueError("minimum_improvement must lie strictly between zero and one")

    duplicates = _duplicate_check(source, target)
    report = {
        "schemaVersion": "nitra-pond-transfer-v1",
        "researchOnly": True,
        "deploymentEligible": False,
        "fieldValidated": False,
        "source": {"pondId": source_id, "audit": source_audit or {}},
        "target": {"pondId": target_id, "audit": target_audit or {}},
        "horizonMinutes": HORIZON_MINUTES,
        "historyIntervalMinutes": step_seconds // 60,
        "featureSchemaVersion": FEATURE_SCHEMA_VERSION,
        "model": {"type": "RandomForestRegressor", **MODEL_SETTINGS},
        "selection": {
            "basedOn": "source_validation_only",
            "minimumRelativeMaeImprovement": minimum_improvement,
            "zeroBaselineOrTie": "persistence",
        },
        "targetUse": "last_20_percent_chronological_holdout_scoring_only",
        "duplicateHistoryAudit": duplicates,
        "runtime": {"python": sys.version.split()[0], "numpy": np.__version__,
                    "scikitLearn": sklearn.__version__},
        "results": {},
        "limitations": [
            "Research-only; neither source units nor sensor calibration are independently verified.",
            "Source-local clocks have unverified UTC offsets; no live telemetry is used.",
            "Data from different files or pond labels is not proof of independent instruments.",
            "Previously inspected pond records do not constitute a pristine blind external test.",
            "Historical sensor flatlines and drift require separate data-quality review.",
            "The target pond is never used for fitting, validation, or model selection.",
            "No biological safety threshold, risk alert, or operational deployment is inferred.",
        ],
    }
    for code in FORECAST_PARAMETERS:
        source_values = source.get(code, {})
        target_values = target.get(code, {})
        row = {
            "status": "unavailable",
            "sourceObservations": len(source_values),
            "targetObservations": len(target_values),
        }
        if not source_values or not target_values:
            row["reason"] = "Missing source or target observations"
            report["results"][code] = row
            continue
        src = _windows(source_values, step_seconds)
        dst = _windows(target_values, step_seconds)
        if src["status"] != "ready" or dst["status"] != "ready":
            row["reason"] = {
                "source": src.get("reason"),
                "target": dst.get("reason"),
            }
            row["usableWindows"] = {"source": src["samples"], "target": dst["samples"]}
            report["results"][code] = row
            continue

        train, validation, source_test = (src["split"][key] for key in ("train", "validation", "test"))
        target_test = dst["split"]["test"]
        model = RandomForestRegressor(**MODEL_SETTINGS)
        model.fit(src["x"][train], src["y"][train])

        def measure(data: dict, indices: np.ndarray) -> dict:
            actual = data["y"][indices]
            return {
                "persistence": scores(actual, data["x"][indices, 0]),
                "randomForest": scores(actual, model.predict(data["x"][indices])),
            }

        val_scores = measure(src, validation)
        selected, improvement = _choose(val_scores, minimum_improvement)
        source_scores = measure(src, source_test)
        target_scores = measure(dst, target_test)
        source_mae = source_scores[selected]["mae"]
        row.update({
            "status": "evaluated_not_deployed",
            "samples": {
                "sourceTrain": len(train), "sourceValidation": len(validation),
                "sourceTest": len(source_test), "targetHeldout": len(target_test),
            },
            "validation": val_scores,
            "selectedOnSourceValidation": selected,
            "sourceValidationRelativeMaeImprovement": improvement,
            "sourceTest": source_scores,
            "targetHeldout": target_scores,
            "selectedTargetHeldout": target_scores[selected],
            "targetToSourceTestMaeRatio": (
                target_scores[selected]["mae"] / source_mae if source_mae > 0 else None
            ),
            "targetLabelsUsedForModelSelection": False,
        })
        report["results"][code] = row
    return report


def _load_datasets(args: argparse.Namespace) -> tuple[dict, dict, dict, dict, str, str, str, str, int]:
    if args.dataset == "hourly":
        if args.source is None or args.target is None or args.input is not None:
            raise ValueError("hourly requires --source and --target (and no --input)")
        source_path = args.source.resolve()
        target_path = args.target.resolve()
        if source_path == target_path:
            raise ValueError("Source and target files must be different")
        source_hash, target_hash = _checksum(source_path), _checksum(target_path)
        source, source_audit = load_monteria(source_path)
        target, target_audit = load_monteria(target_path)
        return (source, target, source_audit, target_audit, str(source_path),
                str(target_path), source_hash, target_hash, 3600)

    if args.input is None or args.source is not None or args.target is not None:
        raise ValueError("kaggle requires --input (not --source/--target)")
    if args.source_member == args.target_member:
        raise ValueError("Source and target members must be different")
    source_hash = _checksum(args.input, args.source_member)
    target_hash = _checksum(args.input, args.target_member)
    source, source_audit = load_kaggle(args.input, args.source_member)
    target, target_audit = load_kaggle(args.input, args.target_member)
    return (source, target, source_audit, target_audit, args.source_member,
            args.target_member, source_hash, target_hash, 300)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline four-target, pond-to-pond forecast transfer")
    parser.add_argument("--dataset", choices=("hourly", "kaggle"), required=True)
    parser.add_argument("--source", type=Path, help="Source pond normalized hourly CSV")
    parser.add_argument("--target", type=Path, help="Target pond normalized hourly CSV")
    parser.add_argument("--input", type=Path, help="ZIP with two Kaggle pond CSV members")
    parser.add_argument("--source-member", default="IoTPond3.csv")
    parser.add_argument("--target-member", default="IoTPond4.csv")
    parser.add_argument("--output", type=Path, required=True, help="Research-only JSON report")
    args = parser.parse_args(argv)
    try:
        source, target, source_audit, target_audit, source_id, target_id, source_hash, target_hash, step = _load_datasets(args)
        if source_hash == target_hash:
            raise ValueError("Source and target have identical content; refusing transfer evaluation")
        report = evaluate_transfer(
            source, target, source_id=source_id, target_id=target_id,
            step_seconds=step, source_audit=source_audit, target_audit=target_audit,
        )
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
    report["source"]["sha256"] = source_hash
    report["target"]["sha256"] = target_hash
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for code, row in report["results"].items():
        if row["status"] != "evaluated_not_deployed":
            print(f"{code}: unavailable ({row['reason']})")
        else:
            chosen = row["selectedOnSourceValidation"]
            print(f"{code}: source-selected={chosen}; target holdout MAE "
                  f"{row['selectedTargetHeldout']['mae']:.4f}")
    print(f"Research report: {args.output}")
    print("RESEARCH ONLY: model selection excludes target labels; no deployment approval")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
