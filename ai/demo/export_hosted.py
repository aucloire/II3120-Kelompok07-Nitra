"""Export trusted self-trained models to reviewable, non-executable JSON assets."""

import argparse
import json
import math
import shutil
import tempfile
from pathlib import Path

import numpy as np
from sklearn.ensemble import RandomForestRegressor

from ai.demo import auxiliary, generate_data
from ai.demo.features import HISTORY_POINTS, feature_vector
from ai.demo.inference import load_model
from ai.demo.train import DEFAULT_MODEL
from backend.app.services.model_inference import MAX_BYTES, SCHEMA, predict_delta, validate_forest

OUTPUT = Path("backend/app/demo_models")


def encode(model, manifest: dict, code: str) -> dict:
    if not isinstance(model, RandomForestRegressor):
        raise ValueError(f"{code} requires the selected Random Forest model")
    trees = []
    for estimator in model.estimators_:
        tree = estimator.tree_
        nodes = []
        for i in range(tree.node_count):
            if tree.children_left[i] == -1:
                nodes.append([float(tree.value[i, 0, 0])])
            else:
                nodes.append([int(tree.feature[i]), float(tree.threshold[i]),
                              int(tree.children_left[i]), int(tree.children_right[i])])
        trees.append(nodes)
    keys = ("parameterCode", "featureNames", "scope", "deploymentEligible", "modelVersion",
            "artifactSha256", "datasetSha256", "historyPoints", "intervalMinutes", "horizonMinutes",
            "predictionKind", "featureVersion", "generatorVersion", "scikitLearnVersion", "numpyVersion")
    return validate_forest({"schema": SCHEMA, **{key: manifest[key] for key in keys}, "trees": trees}, code)


def parity(model, forest: dict, code: str) -> dict:
    series = ([generate_data.trajectory(30000 + i) for i in range(12)] if code == "DO"
              else auxiliary.dataset(code)["test"])
    vectors = [feature_vector(values[i-HISTORY_POINTS+1:i+1])
               for values in series for i in range(HISTORY_POINTS-1, len(values)-12)]
    # Probe actual float32 decisions on both sides of learned split thresholds.
    for tree in forest["trees"]:
        for node in tree[:8]:
            if len(node) == 4:
                feature, threshold, *_ = node
                for direction in (-np.inf, np.inf):
                    x = list(vectors[0])
                    x[feature] = float(np.nextafter(np.float32(threshold), np.float32(direction)))
                    vectors.append(x)
    expected = model.predict(np.asarray(vectors, dtype=float))
    actual = [predict_delta(forest, vector) for vector in vectors]
    error = max(abs(float(a)-b) for a, b in zip(expected, actual, strict=True))
    if not math.isfinite(error) or error > 1e-10:
        raise ValueError(f"{code} model parity failed: {error}")
    return {"cases": len(vectors), "maxAbsoluteDeltaError": error}


def export(do_dir: Path, auxiliary_root: Path, output: Path, *, trusted: bool) -> dict:
    if not trusted:
        raise ValueError("Explicit trust in self-trained local artifacts is required")
    if output.exists():
        raise ValueError("Output exists. Choose a new directory to avoid overwriting model assets")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix="hosted-models-", dir=output.parent))
    report = {}
    try:
        for code, source in (("DO", do_dir), ("PH", auxiliary_root / "ph"),
                             ("TEMPERATURE", auxiliary_root / "temperature")):
            model, manifest = load_model(source, trusted_local_artifacts=True, parameter_code=code)
            forest = encode(model, manifest, code)
            target = temporary / f"{code.lower()}.json"
            target.write_text(json.dumps(forest, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")
            size = target.stat().st_size
            if size > MAX_BYTES:
                raise ValueError(f"{code} exceeds the hosted model size budget")
            # Verify the serialized representation, not just the in-memory exporter output.
            restored = validate_forest(json.loads(target.read_text(encoding="utf-8")), code)
            report[code] = {**parity(model, restored, code), "bytes": size,
                            "modelVersion": forest["modelVersion"], "sourceSha256": forest["artifactSha256"]}
        temporary.rename(output)
    except Exception:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--do-dir", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--aux-root", type=Path, default=auxiliary.DEFAULT_ROOT)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--trusted-local-artifacts", action="store_true")
    args = parser.parse_args()
    try:
        report = export(args.do_dir, args.aux_root, args.output, trusted=args.trusted_local_artifacts)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps({"status": "exported", "models": report}, indent=2))


if __name__ == "__main__":
    main()
