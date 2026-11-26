import pytest
from test_auth_security import context as context


@pytest.fixture(autouse=True)
def isolate_ingest_credentials(monkeypatch):
    monkeypatch.delenv("NITRA_IOT_API_KEYS_JSON", raising=False)
    monkeypatch.delenv("NITRA_SIMULATION_API_KEYS_JSON", raising=False)
