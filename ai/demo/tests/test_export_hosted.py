import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from sklearn.ensemble import RandomForestRegressor

from ai.demo.export_hosted import encode, export
from ai.demo.features import FEATURE_NAMES
from backend.app.services.model_inference import predict_delta


class HostedExportTests(unittest.TestCase):
    def test_exact_learned_tree_evaluation(self):
        rng = np.random.default_rng(42)
        x = rng.normal(size=(256, 17))
        y = 0.2*x[:, 0] - x[:, 3]**2
        model = RandomForestRegressor(n_estimators=80, max_depth=12, min_samples_leaf=8,
                                      n_jobs=1, random_state=42).fit(x, y)
        manifest = {"parameterCode":"DO", "featureNames":list(FEATURE_NAMES),
                    "scope":"synthetic_demonstration_only", "deploymentEligible":False,
                    "modelVersion":"demo-do-random-forest-v1", "artifactSha256":"a"*64,
                    "datasetSha256":"b"*64, "historyPoints":12, "intervalMinutes":5,
                    "horizonMinutes":60, "predictionKind":"delta_from_latest",
                    "featureVersion":"demo-do-lags-v1", "generatorVersion":"synthetic-do-v1",
                    "scikitLearnVersion":"test", "numpyVersion":"test"}
        forest = encode(model, manifest, "DO")
        probe = rng.normal(size=(256, 17))
        np.testing.assert_allclose([predict_delta(forest, list(row)) for row in probe],
                                   model.predict(probe), atol=1e-10, rtol=0)

    def test_requires_explicit_trust_and_new_output(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            with self.assertRaisesRegex(ValueError, "trust"):
                export(path, path, path / "output", trusted=False)
            with self.assertRaisesRegex(ValueError, "exists"):
                export(path, path, path, trusted=True)


if __name__ == "__main__":
    unittest.main()
