from fastapi.testclient import TestClient

from app.main import app


def test_health_reports_ok():
    with TestClient(app) as client:
        res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["app"] == "ProjectPilot"


def test_cors_exposes_retry_after_to_the_browser():
    with TestClient(app) as client:
        res = client.get("/api/health", headers={"Origin": "http://localhost:3000"})
    exposed = res.headers.get("access-control-expose-headers", "")
    assert "Retry-After" in exposed and "X-Review-Id" in exposed
