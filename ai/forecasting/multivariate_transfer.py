"""Compare univariate and multivariate forecasts without target-pond model selection.

Exploratory analysis only: all candidate models train on the source pond; model
selection uses only its validation set. The target pond is strictly for scoring.
No trained artifacts or operational predictions are emitted.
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
from ai.forecasting.features import FEATURE_COUNT, FEATURE_SCHEMA_VERSION, HISTORY_POINTS
from ai.forecasting.transfer_validation import _duplicate_check
from ai.forecasting.transfer_diagnostics import heldout_diagnostics
from ai.forecasting.shift_diagnostics import source_target_shift_audit

MODEL_PARAMETERS = {
    "n_estimators": 80,
    "max_depth": 12,
    "min_samples_leaf": 3,
    "random_state": 42,
    "n_jobs": 1,
}
MINIMUM_RELATIVE_IMPROVEMENT = 0.05


def aligned_windows(
    data: dict[str, dict[int, float]],
    parameter: str,
    feature_codes: tuple[str, ...],
    step_seconds: int,
) -> dict:
    """Keep only origins with six exact historical points for every covariate.

    The label comes exclusively from the target parameter at origin + 60 min.
    No future covariate values, interpolation, or cross-pond label information
    can enter the feature vectors. All candidate models share the same samples.
    """
    if parameter not in FORECAST_PARAMETERS or parameter not in feature_codes:
        raise ValueError("Forecast target must be one of the shared features")
    if len(set(feature_codes)) != len(feature_codes) or any(
        code not in FORECAST_PARAMETERS for code in feature_codes
    ):
        raise ValueError("Feature codes must be unique supported parameters")
    if step_seconds not in (300, 3600):
        raise ValueError("Only five-minute or hourly sources are supported")
    x_uni, y, origins, targets = build_windows(data.get(parameter, {}), step_seconds)
    aux = [code for code in feature_codes if code != parameter]
    valid_indices = []
    extra_features = []
    for idx, origin in enumerate(origins):
        if not np.isfinite(y[idx]):
            continue
        history = []
        for code in aux:
            observations = data.get(code, {})
            values = [observations.get(int(origin) - offset * step_seconds)
                      for offset in range(HISTORY_POINTS)]
            if any(value is None or not np.isfinite(value) for value in values):
                break
            history.extend(values)
        else:
            valid_indices.append(idx)
            extra_features.append(history)
    indices = np.asarray(valid_indices, dtype=np.int64)
    expected_columns = FEATURE_COUNT + len(aux) * HISTORY_POINTS
    if len(indices):
        extras = np.asarray(extra_features, dtype=float).reshape(len(indices), -1)
        x_multi = np.column_stack((x_uni[indices], extras))
    else:
        x_multi = np.empty((0, expected_columns), dtype=float)
    return {
        "univariate": x_uni[indices],
        "multivariate": x_multi,
        "labels": y[indices],
        "origins": origins[indices],
        "targets": targets[indices],
        "featureCodes": [parameter, *aux],
        "featureColumns": expected_columns,
    }


def choose_on_source(validation: dict, minimum_improvement: float = MINIMUM_RELATIVE_IMPROVEMENT) -> str:
    """A model needs a material MAE improvement over persistence on source validation.

    Univariate RF wins exact ties against multivariate RF to avoid complexity
    without benefit. Target-pond metrics are not an argument to this function.
    """
    if not 0 < minimum_improvement < 1:
        raise ValueError("Minimum improvement must lie between zero and one")
    baseline = validation["persistence"]["mae"]
    if baseline <= 0:
        return "persistence"
    selected, best = "persistence", float("inf")
    threshold = baseline * (1 - minimum_improvement)
    for name in ("univariateRandomForest", "multivariateRandomForest"):
        mae = validation[name]["mae"]
        if mae <= threshold and mae < best:  # exact ties favor the simpler model
            selected, best = name, mae
    return selected


def evaluate_multivariate_transfer(
    source: dict[str, dict[int, float]],
    target: dict[str, dict[int, float]],
    *,
    source_id: str,
    target_id: str,
    step_seconds: int,
    minimum_improvement: float = MINIMUM_RELATIVE_IMPROVEMENT,
    source_audit: dict | None = None,
    target_audit: dict | None = None,
) -> dict:
    if not source_id.strip() or not target_id.strip() or source_id == target_id:
        raise ValueError("Source and target must name different ponds")
    if step_seconds not in (300, 3600):
        raise ValueError("Only five-minute or hourly sources are supported")
    if not 0 < minimum_improvement < 1:
        raise ValueError("Minimum improvement must lie between zero and one")
    duplicates = _duplicate_check(source, target)
    shared = tuple(code for code in FORECAST_PARAMETERS if source.get(code) and target.get(code))
    report = {
        "schemaVersion": "nitra-multivariate-transfer-v1",
        "researchOnly": True,
        "deploymentEligible": False,
        "fieldValidated": False,
        "source": {"pondId": source_id, "audit": source_audit or {}},
        "target": {"pondId": target_id, "audit": target_audit or {}},
        "sharedHistoricalParameters": list(shared),
        "horizonMinutes": 60,
        "historyIntervalMinutes": step_seconds // 60,
        "featureSchema": {
            "baseVersion": FEATURE_SCHEMA_VERSION,
            "historyPoints": HISTORY_POINTS,
            "auxiliaryLagOrder": "latest_first",
            "missingHistory": "exclude_window_no_imputation",
            "featuresIncludeFutureValues": False,
        },
        "model": {"type": "RandomForestRegressor", **MODEL_PARAMETERS},
        "selection": {
            "basedOn": "source_validation_only",
            "minimumRelativeMaeImprovement": minimum_improvement,
            "tiePreference": "persistence_then_univariate_then_multivariate",
        },
        "targetUse": "last_20_percent_chronological_holdout_scoring_only",
        "duplicateHistoryAudit": duplicates,
        "runtime": {"python": sys.version.split()[0], "numpy": np.__version__,
                    "scikitLearn": sklearn.__version__},
        "results": {},
        "limitations": [
            "Research-only; no physical-unit, clock-offset, calibration, or field validity approval.",
            "The source-only selection must not be revised using target metrics.",
            "All three candidates use matched historical windows per target; missing values are not filled.",
            "Observed target-pond test labels are used only for reporting held-out error.",
            "No biological thresholds, risk alerts, control commands, or live model activation.",
            "Previously explored data is diagnostic rather than pristine blind external validation.",
            "Error quantiles, chronological slices, and past-only exact flatlines are diagnostic; never used to choose a model.",
            "The source-train P90 change cutoff and held-out change groups are diagnostics only; never used for selection.",
        ],
    }
    for code in FORECAST_PARAMETERS:
        row: dict = {"status": "unavailable", "sourceObservations": len(source.get(code, {})),
                     "targetObservations": len(target.get(code, {}))}
        if code not in shared:
            row["reason"] = "Missing source or target observations"
            report["results"][code] = row
            continue
        if len(shared) < 2:
            row["reason"] = "No shared auxiliary parameter for multivariate comparison"
            report["results"][code] = row
            continue
        src = aligned_windows(source, code, shared, step_seconds)
        dst = aligned_windows(target, code, shared, step_seconds)
        try:
            src_split = purged_split(src["origins"], src["targets"])
            dst_split = purged_split(dst["origins"], dst["targets"])
        except ValueError as exc:
            row["reason"] = str(exc)
            row["usableWindows"] = {"source": len(src["labels"]), "target": len(dst["labels"])}
            report["results"][code] = row
            continue
        train, validation, source_test = (src_split[k] for k in ("train", "validation", "test"))
        target_test = dst_split["test"]
        univariate = RandomForestRegressor(**MODEL_PARAMETERS)
        multivariate = RandomForestRegressor(**MODEL_PARAMETERS)
        univariate.fit(src["univariate"][train], src["labels"][train])
        multivariate.fit(src["multivariate"][train], src["labels"][train])

        def measure(data: dict, indices: np.ndarray) -> dict:
            actual = data["labels"][indices]
            return {
                "persistence": scores(actual, data["univariate"][indices, 0]),
                "univariateRandomForest": scores(actual, univariate.predict(data["univariate"][indices])),
                "multivariateRandomForest": scores(actual, multivariate.predict(data["multivariate"][indices])),
            }

        def selected_predictions(data: dict, indices: np.ndarray, name: str) -> np.ndarray:
            if name == "persistence":
                return data["univariate"][indices, 0]
            if name == "univariateRandomForest":
                return univariate.predict(data["univariate"][indices])
            return multivariate.predict(data["multivariate"][indices])

        validation_scores = measure(src, validation)
        selected = choose_on_source(validation_scores, minimum_improvement)
        source_scores = measure(src, source_test)
        target_scores = measure(dst, target_test)
        source_selected_mae = source_scores[selected]["mae"]
        row.update({
            "status": "evaluated_not_deployed",
            "featureCodes": src["featureCodes"],
            "featureColumns": src["featureColumns"],
            "comparableSamples": {
                "sourceTrain": len(train), "sourceValidation": len(validation),
                "sourceTest": len(source_test), "targetHeldout": len(target_test),
            },
            "validation": validation_scores,
            "selectedOnSourceValidation": selected,
            "sourceTest": source_scores,
            "targetHeldout": target_scores,
            "selectedTargetHeldout": target_scores[selected],
            "targetToSourceTestMaeRatio": (
                target_scores[selected]["mae"] / source_selected_mae if source_selected_mae > 0 else None
            ),
            "targetLabelsUsedForModelSelection": False,
            "shiftDiagnostics": source_target_shift_audit(
                src["labels"][train],
                src["univariate"][train, 0],
                dst["labels"][target_test],
                dst["univariate"][target_test, 0],
                selected_predictions(dst, target_test, selected),
            ),
            "targetDiagnostics": heldout_diagnostics(
                dst["labels"][target_test],
                selected_predictions(dst, target_test, selected),
                dst["univariate"][target_test, 0],
                dst["origins"][target_test],
                dst["targets"][target_test],
                target[code],
                step_seconds,
            ),
        })
        report["results"][code] = row
    return report


def _file_sha256(path: Path, member: str | None = None) -> str:
    checksum = hashlib.sha256()
    if member is not None:
        with zipfile.ZipFile(path) as archive, archive.open(member) as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                checksum.update(chunk)
    else:
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                checksum.update(chunk)
    return checksum.hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Research-only matched multivariate transfer evaluation")
    parser.add_argument("--dataset", choices=("hourly", "kaggle"), required=True)
    parser.add_argument("--source", type=Path, help="Source pond hourly CSV")
    parser.add_argument("--target", type=Path, help="Target pond hourly CSV")
    parser.add_argument("--input", type=Path, help="ZIP containing Kaggle pond CSV members")
    parser.add_argument("--source-member", default="IoTPond3.csv")
    parser.add_argument("--target-member", default="IoTPond4.csv")
    parser.add_argument("--output", type=Path, required=True, help="JSON research report")
    args = parser.parse_args(argv)
    try:
        if args.dataset == "hourly":
            if args.source is None or args.target is None or args.input is not None:
                raise ValueError("hourly requires --source and --target, without --input")
            if args.source.resolve() == args.target.resolve():
                raise ValueError("Source and target files must differ")
            sha_source, sha_target = _file_sha256(args.source), _file_sha256(args.target)
            source, source_audit = load_monteria(args.source)
            target, target_audit = load_monteria(args.target)
            source_id, target_id, step = str(args.source.resolve()), str(args.target.resolve()), 3600
        else:
            if args.input is None or args.source is not None or args.target is not None:
                raise ValueError("kaggle requires --input, without --source or --target")
            if args.source_member == args.target_member:
                raise ValueError("Source and target members must differ")
            sha_source = _file_sha256(args.input, args.source_member)
            sha_target = _file_sha256(args.input, args.target_member)
            source, source_audit = load_kaggle(args.input, args.source_member)
            target, target_audit = load_kaggle(args.input, args.target_member)
            source_id, target_id, step = args.source_member, args.target_member, 300
        if sha_source == sha_target:
            raise ValueError("Source and target datasets are byte-identical")
        report = evaluate_multivariate_transfer(
            source, target, source_id=source_id, target_id=target_id, step_seconds=step,
            source_audit=source_audit, target_audit=target_audit,
        )
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
    report["source"]["sha256"] = sha_source
    report["target"]["sha256"] = sha_target
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for parameter, row in report["results"].items():
        if row["status"] == "unavailable":
            print(f"{parameter}: unavailable ({row['reason']})")
        else:
            name = row["selectedOnSourceValidation"]
            print(f"{parameter}: source-selected={name}, target MAE={row['selectedTargetHeldout']['mae']:.4f}")
    print(f"Research report: {args.output}")
    print("RESEARCH ONLY: no live deployment or safety threshold inferred")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
