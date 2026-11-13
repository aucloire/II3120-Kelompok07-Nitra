from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_is_process_liveness_only():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_openapi_contains_approved_monitoring_endpoints():
    response = client.get("/openapi.json")
    assert response.status_code == 200
    assert {
        "/api/v1/ponds",
        "/api/v1/ponds/{pondId}/readings",
        "/api/v1/ponds/{pondId}/readings/latest",
    }.issubset(response.json()["paths"])
