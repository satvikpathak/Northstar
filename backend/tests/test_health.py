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


def test_the_demo_flag_is_cached_between_health_pings(monkeypatch):
    """Keep-warm pings every few minutes must not each run a database query on a demo stack."""
    import app.main as main
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "seed_demo", True)
    opened = []
    real_session = main.Session
    monkeypatch.setattr(main, "Session", lambda *a, **k: opened.append(1) or real_session(*a, **k))

    main.clear_demo_cache()
    assert main.demo_available() is False  # no demo accounts in the test database
    assert main.demo_available() is False
    assert len(opened) == 1  # the second answer came from the cache

    monkeypatch.setattr(get_settings(), "health_demo_cache_s", 0)  # 0 = no cache: every ping asks again
    main.clear_demo_cache()
    main.demo_available()
    main.demo_available()
    assert len(opened) == 3
    main.clear_demo_cache()  # leave no cached answer for later tests
