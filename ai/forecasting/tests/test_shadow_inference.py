"""Safe shadow diagnostics: no operational predictions or untrusted model execution."""

import csv
import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import httpx
import joblib
import numpy as np
import sklearn
from sklearn.dummy import DummyRegressor

from ai.forecasting.features import FEATURE_COUNT, FEATURE_SCHEMA_VERSION
from ai.shadow_inference import (
    ShadowError,
    evaluate_compatibility,
    main,
    read_manifest,
    run_replay,
    run_telemetry,
)
from iot.telemetry_preflight import PreflightError

NOW = datetime(2026, 11, 25, 3, 0, tzinfo=timezone.utc)


def rows(parameter="DO", source="simulation", count=37):
    units = {"DO": "mg/L", "PH": None, "TEMPERATURE": "°C", "SALINITY": "ppt"}
    return [{
        "readingId": f"R-{i}", "parameterCode": parameter,
        "value": 5.0 + i * 0.01, "unit": units[parameter],
        "recordedAt": (NOW - timedelta(minutes=5 * i)).isoformat(),
        "sourceType": source,
        "sourceIdentifier": "SIM-E2E" if source == "simulation" else None,
        "deviceId": "SEN-001" if source == "iot" else None,
        "validationStatus": "valid",
    } for i in range(count)]


def local_manifest(model_dir: Path, *, interval=60, parameter="DO", create_artifact=True) -> dict:
    version = "monteria-do-rf60-research-v1"
    artifact = model_dir / (version + ".joblib")
    if create_artifact:
        # Test fixture only. The telemetry path must NEVER call joblib.load().
        artifact.write_bytes(b"local-test-artifact-not-an-executable-model")
    entry = {
        "modelVersion": version, "parameterCode": parameter,
        "status": "research_selected", "deploymentEligible": False,
        "featureSchemaVersion": FEATURE_SCHEMA_VERSION, "featureCount": FEATURE_COUNT,
        "historyPoints": 6, "historyIntervalMinutes": interval,
        "horizonMinutes": 60,
        "sourceTimestampSemantics": "local_unspecified_no_verified_utc_offset",
        "dataUnitVerifiedForBackend": False,
        "artifactFile": artifact.name,
        "artifactSha256": hashlib.sha256(artifact.read_bytes()).hexdigest() if create_artifact else "0" * 64,
    }
    return {"deploymentStatus": "research_only_not_integrated", "models": {parameter: entry}}


class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.model_dir = Path(self.tmp.name)
        self.manifest = local_manifest(self.model_dir)
        self.good_quality = {"inputStatus": "ready"}

    def assess(self, interval=5, quality=None, manifest=None, parameter="DO"):
        return evaluate_compatibility(
            self.manifest if manifest is None else manifest, self.model_dir,
            parameter, self.good_quality if quality is None else quality, interval,
        )

    def test_five_minute_data_cannot_reuse_hourly_model(self):
        result = self.assess()
        self.assertEqual(result["modelCompatibility"], "incompatible")
        self.assertIn("SAMPLING_INTERVAL_MISMATCH", result["reasonCodes"])
        self.assertIn("TIME_BASIS_INCOMPATIBLE", result["reasonCodes"])
        self.assertIn("MODEL_UNIT_UNVERIFIED", result["reasonCodes"])
        self.assertIn("SOURCE_DOMAIN_UNVERIFIED", result["reasonCodes"])
        self.assertIsNone(result["shadowPrediction"])
        self.assertFalse(result["deploymentEligible"])

    def test_even_matching_hourly_cadence_is_not_approved(self):
        result = self.assess(interval=60)
        self.assertNotIn("SAMPLING_INTERVAL_MISMATCH", result["reasonCodes"])
        self.assertIn("NO_APPROVED_OPERATIONAL_MODEL", result["reasonCodes"])
        self.assertIn("TIME_BASIS_INCOMPATIBLE", result["reasonCodes"])
        self.assertEqual(result["predictionStatus"], "unavailable")

    def test_degraded_history_is_explicit(self):
        result = self.assess(quality={"inputStatus": "degraded"})
        self.assertIn("INPUT_QUALITY_NOT_READY", result["reasonCodes"])

    def test_missing_source_history_is_explicit(self):
        result = self.assess(quality={"inputStatus": "unavailable"})
        self.assertIn("INPUT_QUALITY_NOT_READY", result["reasonCodes"])

    def test_no_manifest_reason(self):
        result = evaluate_compatibility(None, self.model_dir, "DO", self.good_quality, 5)
        self.assertIn("RESEARCH_MANIFEST_MISSING", result["reasonCodes"])
        self.assertFalse(result["deploymentEligible"])

    def test_salinity_unavailable_even_with_a_manifest(self):
        result = self.assess(parameter="SALINITY")
        self.assertIn("NO_RESEARCH_MODEL_FOR_PARAMETER", result["reasonCodes"])
        self.assertIsNone(result["shadowPrediction"])

    def test_missing_model_entry(self):
        result = self.assess(parameter="PH")
        self.assertIn("NO_RESEARCH_MODEL_FOR_PARAMETER", result["reasonCodes"])

    def test_bad_feature_contract(self):
        self.manifest["models"]["DO"]["featureCount"] = 999
        result = self.assess(interval=60)
        self.assertIn("FEATURE_SCHEMA_INCOMPATIBLE", result["reasonCodes"])

    def test_missing_research_artifact(self):
        self.manifest["models"]["DO"]["artifactFile"] = "missing.joblib"
        self.manifest["models"]["DO"]["modelVersion"] = "missing"
        result = self.assess()
        self.assertIn("RESEARCH_ARTIFACT_MISSING", result["reasonCodes"])

    def test_unexpected_path_cannot_read_outside_model_dir(self):
        self.manifest["models"]["DO"]["artifactFile"] = "../private.joblib"
        result = self.assess()
        self.assertIn("ARTIFACT_METADATA_INVALID", result["reasonCodes"])

    def test_artifact_checksum_tampered(self):
        self.manifest["models"]["DO"]["artifactSha256"] = "0" * 64
        result = self.assess()
        self.assertIn("RESEARCH_ARTIFACT_CHECKSUM_MISMATCH", result["reasonCodes"])

    def test_manifest_invalid_reports_sanitized_failure(self):
        (self.model_dir / "manifest.json").write_text("{not JSON}", encoding="utf-8")
        with self.assertRaisesRegex(ShadowError, "unreadable or invalid"):
            read_manifest(self.model_dir)

    def test_manifest_oversize_rejected(self):
        (self.model_dir / "manifest.json").write_bytes(b"x" * (1024 * 1024 + 1))
        with self.assertRaises(ShadowError):
            read_manifest(self.model_dir)

    def test_model_downgrade_flag_is_not_approval(self):
        self.manifest["models"]["DO"]["deploymentEligible"] = True
        result = self.assess()
        self.assertIn("MODEL_NOT_APPROVED", result["reasonCodes"])
        self.assertFalse(result["deploymentEligible"])


class TelemetryHTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.model_dir = Path(self.tmp.name)
        (self.model_dir / "manifest.json").write_text(json.dumps(local_manifest(self.model_dir)))

    def test_authenticated_get_only_with_simulator(self):
        calls = []

        def handler(request):
            calls.append(request)
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.headers["Authorization"], "Bearer test-private-token")
            self.assertEqual(request.url.params["parameterCode"], "DO")
            return httpx.Response(200, json={"readings": rows()})

        def factory(**kwargs):
            self.assertFalse(kwargs["follow_redirects"])
            self.assertFalse(kwargs["trust_env"])
            return httpx.Client(transport=httpx.MockTransport(handler), **kwargs)

        with patch("joblib.load", side_effect=AssertionError("Must not load .joblib")):
            report = run_telemetry(
                base_url="http://localhost:8002", pond_id="P001", parameters=("DO",),
                token="test-private-token", model_dir=self.model_dir,
                expected_source_type="simulation", expected_source_id="SIM-E2E",
                as_of=NOW, client_factory=factory,
            )
        self.assertEqual(len(calls), 1)
        self.assertTrue(report["researchOnly"])
        self.assertFalse(report["writesPerformed"])
        self.assertIsNone(report["parameters"]["DO"]["shadowPrediction"])
        self.assertIn("SAMPLING_INTERVAL_MISMATCH", report["parameters"]["DO"]["reasonCodes"])
        self.assertIn("SIMULATION_SOURCE", report["telemetryQuality"]["DO"]["reasonCodes"])
        self.assertNotIn("test-private-token", json.dumps(report))

    def test_iot_utc_data_even_when_input_ready_is_blocked(self):
        def factory(**kwargs):
            return httpx.Client(transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={"readings": rows(source="iot")})
            ), **kwargs)
        report = run_telemetry(
            base_url="http://localhost:8002", pond_id="P001", parameters=("DO",),
            token="private", model_dir=self.model_dir,
            expected_source_type="iot", expected_source_id="SEN-001",
            as_of=NOW, client_factory=factory,
        )
        self.assertEqual(report["telemetryQuality"]["DO"]["inputStatus"], "ready")
        self.assertFalse(report["deploymentEligible"])
        self.assertEqual(report["predictionStatus"], "unavailable")

    def test_blank_token_no_network(self):
        with self.assertRaises(PreflightError):
            run_telemetry(base_url="http://localhost:8002", pond_id="P001",
                          parameters=("DO",), token="", model_dir=self.model_dir)


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.models = self.root / "models"
        self.models.mkdir()
        self.source = self.root / "monteria_hourly.csv"
        self.origin = datetime(2024, 5, 24, 20)
        with self.source.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["timestamp", "DO", "PH", "TEMPERATURE"])
            for i in range(8):
                writer.writerow([(self.origin - timedelta(hours=7 - i)).isoformat(), 5.5, 7.0, 28.0])
        model = DummyRegressor(strategy="constant", constant=5.9)
        model.fit(np.ones((5, FEATURE_COUNT)), np.ones(5))
        version = "monteria-do-rf60-test-research-v1"
        artifact = self.models / (version + ".joblib")
        joblib.dump({"model": model, "parameterCode": "DO", "modelVersion": version,
                     "featureSchemaVersion": FEATURE_SCHEMA_VERSION, "status": "research_only"}, artifact)
        source_hash = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.manifest = local_manifest(self.models)
        entry = self.manifest["models"]["DO"]
        entry.update({
            "modelVersion": version,
            "artifactFile": artifact.name,
            "artifactSha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
            "sourceSha256": source_hash,
            "scikitLearnVersion": sklearn.__version__,
        })
        self.manifest["sourceSha256"] = source_hash
        self.save()

    def save(self):
        (self.models / "manifest.json").write_text(json.dumps(self.manifest), encoding="utf-8")

    def run_it(self, **kwargs):
        return run_replay(
            source=self.source, model_dir=self.models,
            parameter="DO", as_of=self.origin.isoformat(),
            trusted_local_artifacts=True, **kwargs,
        )

    def test_replay_opt_in_is_required(self):
        with self.assertRaisesRegex(ShadowError, "--trusted-local-artifacts"):
            run_replay(source=self.source, model_dir=self.models, parameter="DO",
                       as_of=self.origin.isoformat())

    def test_history_replay_produces_research_only_number(self):
        result = self.run_it()
        self.assertEqual(result["mode"], "historical_replay")
        self.assertAlmostEqual(result["shadowPrediction"]["predictedValueSourceScale"], 5.9)
        self.assertEqual(result["shadowPrediction"]["targetAtSourceLocal"], "2024-05-24T21:00:00")
        self.assertEqual(result["predictionStatus"], "unavailable")
        self.assertFalse(result["deploymentEligible"])
        self.assertFalse(result["writesPerformed"])
        self.assertIn("SOURCE_UNIT_UNVERIFIED", result["reasonCodes"])

    def test_wrong_source_sha_blocks_pickle_load(self):
        with self.source.open("a", encoding="utf-8") as handle:
            handle.write("\n")
        with patch("joblib.load", side_effect=AssertionError("Must not load")):
            with self.assertRaisesRegex(ShadowError, "checksum"):
                self.run_it()

    def test_timezone_aware_replay_is_rejected(self):
        with self.assertRaisesRegex(ShadowError, "source-local"):
            run_replay(source=self.source, model_dir=self.models,
                       parameter="DO", as_of=self.origin.isoformat() + "+07:00",
                       trusted_local_artifacts=True)

    def test_manifest_promotion_is_rejected(self):
        self.manifest["models"]["DO"]["deploymentEligible"] = True
        self.save()
        with self.assertRaisesRegex(ShadowError, "incompatible"):
            self.run_it()

    def test_missing_hourly_reading_is_rejected(self):
        self.manifest["sourceSha256"] = hashlib.sha256(self.source.read_bytes()).hexdigest()
        # Synthetically remove one hour and rehash both manifest/source to test gaps.
        data = self.source.read_text().splitlines()
        self.source.write_text("\n".join(data[:4] + data[5:]) + "\n", encoding="utf-8")
        new_hash = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.manifest["sourceSha256"] = new_hash
        self.manifest["models"]["DO"]["sourceSha256"] = new_hash
        self.save()
        with self.assertRaisesRegex(ShadowError, "missing hourly"):
            self.run_it()

    def test_salinity_replay_rejected(self):
        with self.assertRaisesRegex(ShadowError, "No research model"):
            run_replay(source=self.source, model_dir=self.models, parameter="SALINITY",
                       as_of=self.origin.isoformat(), trusted_local_artifacts=True)


if __name__ == "__main__":
    unittest.main()
