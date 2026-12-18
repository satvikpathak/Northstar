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


def test_the_demo_flag_follows_public_demo_without_a_database_query(monkeypatch):
    """Keep-warm pings must not run a database query: the flag is a settings read."""
    import app.main as main
    from app.config import get_settings

    opened = []
    real_session = main.Session
    monkeypatch.setattr(main, "Session", lambda *a, **k: opened.append(1) or real_session(*a, **k))
    assert main.demo_available() is False
    monkeypatch.setattr(get_settings(), "public_demo", True)
    assert main.demo_available() is True
    assert opened == []
