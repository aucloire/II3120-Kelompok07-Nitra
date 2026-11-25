"""Real HTTP + FastAPI + separate PostgreSQL + telemetry preflight E2E tests.

This suite intentionally refuses to run against any ordinary/development database.
The runner creates a disposable nitra_iot_e2e_* DB before invoking these tests.
"""

import hashlib
import json
import os
import secrets
import socket
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import AeratorCommand, Alert, Pond, Prediction
from app.models.users import AppUser
from ai.forecasting.features import FEATURE_COUNT, FEATURE_SCHEMA_VERSION
from ai.shadow_inference import run_telemetry
from iot.simulator.send_readings import IngestError, build_payload, endpoint, post_reading
from iot.telemetry_preflight import run_preflight


def _assert_isolated() -> None:
    url = make_url(os.getenv("DATABASE_URL", ""))
    required = os.environ.get("NITRA_E2E_TEST_DATABASE_URL", "")
    if (
        os.environ.get("NITRA_E2E_TEST_ENABLED") != "1"
        or url.get_backend_name() != "postgresql"
        or url.host != "db"
        or not (url.database or "").startswith("nitra_iot_e2e_")
        or url.render_as_string(hide_password=False) != required
    ):
        pytest.fail("Refusing IoT E2E against anything except the isolated runner database")


@pytest.fixture(scope="module")
def env():
    _assert_isolated()
    engine = create_engine(os.environ["NITRA_E2E_TEST_DATABASE_URL"], pool_pre_ping=True)
    password = secrets.token_urlsafe(32)
    username = "e2e-operator"
    ponds = ("E2E-NORMAL", "E2E-INVALID", "E2E-PARTIAL", "E2E-MIXED", "E2E-STALE", "E2E-REJECT")
    with Session(engine) as db:
        db.add(AppUser(username=username, role="operator", password_hash=hash_password(password)))
        for pond_id in ponds:
            db.add(Pond(id=pond_id, name="Isolated IoT E2E"))
        db.commit()

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    base_url = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=os.environ.copy(),
    )
    try:
        with httpx.Client(timeout=3, trust_env=False) as client:
            for _ in range(80):
                if proc.poll() is not None:
                    pytest.fail("Temporary API process exited before readiness")
                try:
                    if client.get(base_url + "/ready").status_code == 200:
                        break
                except httpx.RequestError:
                    pass
                time.sleep(0.1)
            else:
                pytest.fail("Temporary API server did not become ready")
            login = client.post(
                base_url + "/api/v1/auth/login",
                json={"username": username, "password": password},
            )
            assert login.status_code == 200, login.status_code
            token = login.json()["accessToken"]
            yield {"base": base_url, "client": client, "token": token, "engine": engine}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(Prediction)) == 0, "E2E unexpectedly wrote predictions"
            assert db.scalar(select(func.count()).select_from(AeratorCommand)) == 0, "E2E unexpectedly queued aerator commands"
        engine.dispose()


def _get_history(env, pond, parameter="DO"):
    response = env["client"].get(
        env["base"] + f"/api/v1/ponds/{pond}/readings",
        params={"parameterCode": parameter, "limit": 100},
        headers={"Authorization": "Bearer " + env["token"]},
    )
    assert response.status_code == 200, response.status_code
    return response.json()["readings"]


def _send(env, pond, when, *, mode="normal", source="SIM-E2E-A", sequence=0):
    key = os.environ["NITRA_E2E_SOURCE_KEY_A" if source == "SIM-E2E-A" else "NITRA_E2E_SOURCE_KEY_B"]
    payload = build_payload(mode, source, when, sequence)
    result = post_reading(env["client"], endpoint(env["base"], pond), payload, key, connect_retries=0)
    return result


def _preflight(env, pond, parameters=("DO",), *, max_age=15):
    return run_preflight(
        base_url=env["base"], pond_id=pond, parameters=parameters,
        token=env["token"], expected_source_type="simulation", expected_source_id="SIM-E2E-A",
        interval_minutes=5, max_age_minutes=max_age,
    )


def _recent_slots(count):
    now = datetime.now(timezone.utc)
    latest = now.replace(second=0, microsecond=0, minute=(now.minute // 5) * 5)
    return [latest - timedelta(minutes=5 * i) for i in reversed(range(count))]


def test_normal_simulator_http_post_history_preflight_and_prediction_block(env):
    for n, at in enumerate(_recent_slots(37)):
        assert _send(env, "E2E-NORMAL", at, sequence=n)["validationStatus"] == "valid"
    rows = _get_history(env, "E2E-NORMAL")
    assert len(rows) == 37
    assert all(row["sourceType"] == "simulation" for row in rows)
    assert all(row["sourceIdentifier"] == "SIM-E2E-A" for row in rows)
    assert all(row["deviceId"] is None for row in rows)
    report = _preflight(env, "E2E-NORMAL", ("DO", "PH", "TEMPERATURE", "SALINITY"))
    assert report["predictionStatus"] == "unavailable"
    assert report["deploymentEligible"] is False
    for item in report["parameters"].values():
        assert item["inputStatus"] == "degraded"
        assert item["matchedHistoryPoints"] == 6
        assert item["contextCoverage"] == 1.0
        assert item["sourceIdentityConsistent"] is True
        assert item["sourceIdentityMatchesExpected"] is True
        assert "SIMULATION_SOURCE" in item["reasonCodes"]
    r = env["client"].get(
        env["base"] + "/api/v1/ponds/E2E-NORMAL/predictions/latest",
        headers={"Authorization": "Bearer " + env["token"]},
    )
    assert r.status_code == 200
    assert all(row["predictionStatus"] == "unavailable" for row in r.json()["predictions"])


def test_invalid_measured_value_persists_invalid_without_predicted_value(env):
    result = _send(env, "E2E-INVALID", _recent_slots(1)[0], mode="invalid")
    assert result["validationStatus"] == "invalid"  # HTTP 201 does not mean valid.
    rows = _get_history(env, "E2E-INVALID")
    assert rows[0]["validationStatus"] == "invalid"
    assert rows[0]["value"] == -1.0
    item = _preflight(env, "E2E-INVALID")["parameters"]["DO"]
    assert item["inputStatus"] == "unavailable"
    assert "INVALID_OR_PENDING_READING" in item["reasonCodes"]
    assert item["deploymentEligible"] is False


def test_partial_reading_keeps_missing_parameters_unavailable(env):
    result = _send(env, "E2E-PARTIAL", _recent_slots(1)[0], mode="partial")
    assert result["validationStatus"] == "valid"
    assert len(_get_history(env, "E2E-PARTIAL", "PH")) == 1
    assert _get_history(env, "E2E-PARTIAL", "TEMPERATURE") == []
    report = _preflight(env, "E2E-PARTIAL", ("DO", "PH", "TEMPERATURE", "SALINITY"))
    assert "MISSING_REQUIRED_HISTORY" in report["parameters"]["DO"]["reasonCodes"]
    assert "NO_READINGS" in report["parameters"]["TEMPERATURE"]["reasonCodes"]
    assert report["deploymentEligible"] is False


def test_mixed_simulator_identities_are_rejected(env):
    slots = _recent_slots(7)
    for n, at in enumerate(slots):
        _send(env, "E2E-MIXED", at, sequence=n, source="SIM-E2E-A" if n < 6 else "SIM-E2E-B")
    item = _preflight(env, "E2E-MIXED")["parameters"]["DO"]
    assert item["inputStatus"] == "unavailable"
    assert "MIXED_SOURCE_IDENTITIES" in item["reasonCodes"]
    assert "EXPECTED_SOURCE_ID_MISMATCH" in item["reasonCodes"]
    assert item["deploymentEligible"] is False


def test_stale_sensor_history_is_unavailable(env):
    for n, at in enumerate(_recent_slots(6)):
        _send(env, "E2E-STALE", at - timedelta(hours=4), sequence=n)
    item = _preflight(env, "E2E-STALE")["parameters"]["DO"]
    assert item["inputStatus"] == "unavailable"
    assert "STALE_READING" in item["reasonCodes"]


def test_auth_and_schema_rejection_do_not_persist_rows(env):
    url = endpoint(env["base"], "E2E-REJECT")
    payload = build_payload("normal", "SIM-E2E-A", _recent_slots(1)[0])
    r = env["client"].post(url, json=payload)
    assert r.status_code == 401
    assert env["client"].get(url).status_code == 401
    payload["measurements"][0]["unit"] = "wrong-unit"
    r = env["client"].post(url, json=payload, headers={"X-Device-Key": os.environ["NITRA_E2E_SOURCE_KEY_A"]})
    assert r.status_code == 422
    assert _get_history(env, "E2E-REJECT") == []


def test_post_timeout_does_not_retry_when_delivery_is_uncertain(env):
    calls = []

    def fail(request):
        calls.append(request)
        raise httpx.ReadTimeout("synthetic timeout after request start")

    with httpx.Client(transport=httpx.MockTransport(fail), trust_env=False) as client:
        with pytest.raises(IngestError, match="Delivery uncertain"):
            post_reading(
                client, endpoint(env["base"], "E2E-REJECT"),
                build_payload("normal", "SIM-E2E-A", _recent_slots(1)[0]),
                os.environ["NITRA_E2E_SOURCE_KEY_A"], connect_retries=2,
            )
    assert len(calls) == 1
    assert _get_history(env, "E2E-REJECT") == []


# AI shadow E2E: real HTTP from an isolated PostgreSQL runner, no model unpickling.
# Dedicated test ponds keep these cases independent of the existing IoT tests.


def _create_shadow_pond(env, pond_id):
    with Session(env["engine"]) as db:
        db.add(Pond(id=pond_id, name="Isolated AI Shadow E2E"))
        db.commit()


def _shadow_side_effect_counts(env):
    with Session(env["engine"]) as db:
        return tuple(
            db.scalar(select(func.count()).select_from(model))
            for model in (Prediction, Alert, AeratorCommand)
        )


def _mock_research_manifest(tmp_path):
    """Valid research METADATA, but deliberately NOT a loadable model artifact.

    Telemetry shadow is required to inspect the digest without unpickling; a
    non-joblib sentinel makes that boundary testable with a real HTTP backend.
    """
    model_dir = tmp_path / "untrusted-for-telemetry"
    model_dir.mkdir()
    version = "monteria-do-rf60-shadow-e2e-research-v1"
    artifact = model_dir / f"{version}.joblib"
    artifact.write_bytes(b"sentinel, not a real model; do not unpickle")
    manifest = {
        "deploymentStatus": "research_only_not_integrated",
        "models": {
            "DO": {
                "parameterCode": "DO",
                "modelVersion": version,
                "status": "research_selected",
                "deploymentEligible": False,
                "featureSchemaVersion": FEATURE_SCHEMA_VERSION,
                "featureCount": FEATURE_COUNT,
                "historyPoints": 6,
                "historyIntervalMinutes": 60,
                "horizonMinutes": 60,
                "sourceTimestampSemantics": "local_unspecified_no_verified_utc_offset",
                "dataUnitVerifiedForBackend": False,
                "artifactFile": artifact.name,
                "artifactSha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
            }
        },
    }
    (model_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return model_dir


def _shadow_from_api(env, pond, model_dir, *, parameter="DO"):
    return run_telemetry(
        base_url=env["base"], pond_id=pond, parameters=(parameter,),
        token=env["token"], model_dir=model_dir,
        interval_minutes=5, max_age_minutes=15,
        expected_source_type="simulation", expected_source_id="SIM-E2E-A",
    )


def test_ai_shadow_full_simulator_history_is_incompatible_and_read_only(env, tmp_path, monkeypatch):
    pond = "E2E-AI-SHADOW"
    _create_shadow_pond(env, pond)
    for n, at in enumerate(_recent_slots(37)):
        assert _send(env, pond, at, sequence=n)["validationStatus"] == "valid"
    assert len(_get_history(env, pond)) == 37
    before = _shadow_side_effect_counts(env)
    # No .joblib may be loaded by shadow telemetry, even if the checksum matches.
    import joblib
    monkeypatch.setattr(joblib, "load", lambda *_a, **_kw: pytest.fail("Telemetry unpickled a model"))
    report = _shadow_from_api(env, pond, _mock_research_manifest(tmp_path))
    assert report["mode"] == "telemetry"
    assert report["writesPerformed"] is False
    assert report["predictionStatus"] == "unavailable"
    assert report["deploymentEligible"] is False
    q = report["telemetryQuality"]["DO"]
    assert q["matchedHistoryPoints"] == 6
    assert q["sourceIdentityMatchesExpected"] is True
    assert q["inputStatus"] == "degraded"
    assert "SIMULATION_SOURCE" in q["reasonCodes"]
    item = report["parameters"]["DO"]
    assert item["modelCompatibility"] == "incompatible"
    assert item["shadowPrediction"] is None
    assert {"SAMPLING_INTERVAL_MISMATCH", "TIME_BASIS_INCOMPATIBLE",
            "MODEL_UNIT_UNVERIFIED", "SOURCE_DOMAIN_UNVERIFIED"} <= set(item["reasonCodes"])
    assert _shadow_side_effect_counts(env) == before
    response = env["client"].get(
        env["base"] + f"/api/v1/ponds/{pond}/predictions/latest",
        headers={"Authorization": "Bearer " + env["token"]},
    )
    assert response.status_code == 200
    assert all(row["predictionStatus"] == "unavailable" for row in response.json()["predictions"])


def test_ai_shadow_mixed_source_identities_block_inference_without_writes(env, tmp_path):
    pond = "E2E-AI-MIXED"
    _create_shadow_pond(env, pond)
    for n, at in enumerate(_recent_slots(7)):
        source = "SIM-E2E-A" if n < 6 else "SIM-E2E-B"
        assert _send(env, pond, at, sequence=n, source=source)["validationStatus"] == "valid"
    before = _shadow_side_effect_counts(env)
    report = _shadow_from_api(env, pond, _mock_research_manifest(tmp_path))
    q = report["telemetryQuality"]["DO"]
    assert q["inputStatus"] == "unavailable"
    assert "MIXED_SOURCE_IDENTITIES" in q["reasonCodes"]
    assert report["parameters"]["DO"]["shadowPrediction"] is None
    assert "INPUT_QUALITY_NOT_READY" in report["parameters"]["DO"]["reasonCodes"]
    assert report["writesPerformed"] is False
    assert report["deploymentEligible"] is False
    assert _shadow_side_effect_counts(env) == before


def test_ai_shadow_stale_history_blocks_inference_without_writes(env, tmp_path):
    pond = "E2E-AI-STALE"
    _create_shadow_pond(env, pond)
    for n, at in enumerate(_recent_slots(6)):
        assert _send(env, pond, at - timedelta(hours=4), sequence=n)["validationStatus"] == "valid"
    before = _shadow_side_effect_counts(env)
    report = _shadow_from_api(env, pond, _mock_research_manifest(tmp_path))
    assert report["telemetryQuality"]["DO"]["inputStatus"] == "unavailable"
    assert "STALE_READING" in report["telemetryQuality"]["DO"]["reasonCodes"]
    assert report["parameters"]["DO"]["modelCompatibility"] == "incompatible"
    assert report["parameters"]["DO"]["shadowPrediction"] is None
    assert report["writesPerformed"] is False
    assert report["predictionStatus"] == "unavailable"
    assert _shadow_side_effect_counts(env) == before
