"""Operations: health without the database, readiness with it, gzip, request ids, JSON logs, docs off in
prod."""

import json
import logging

from fastapi.testclient import TestClient

from app.config import get_settings
from app.logging_setup import JsonFormatter
from app.main import create_app


def test_health_does_not_touch_the_database(client, monkeypatch):
    import app.main as main

    def boom(*a, **k):
        raise AssertionError("health must not open a DB session")

    monkeypatch.setattr(main, "ping_database", boom)
    assert client.get("/api/health").status_code == 200


def test_ready_checks_the_database_and_reports_its_round_trip(client):
    """db_ms is the time of one SELECT 1: in production, the API -> Neon round trip."""
    res = client.get("/api/ready")
    body = res.json()
    assert res.status_code == 200 and body["status"] == "ready" and body["db"] is True
    assert isinstance(body["db_ms"], float) and 0 <= body["db_ms"] < 5000


def test_ready_is_503_when_the_database_fails(client, monkeypatch):
    import app.main as main

    def broken():
        raise RuntimeError("db down")

    monkeypatch.setattr(main, "ping_database", broken)
    res = client.get("/api/ready")
    assert res.status_code == 503 and res.json()["db"] is False
    assert "db down" not in res.text


def test_json_responses_are_gzipped(client, student, make_project):
    for i in range(5):
        make_project(student, title=f"Project {i} " + "x" * 200)
    res = client.get("/api/projects", headers=student.headers | {"Accept-Encoding": "gzip"})
    assert res.status_code == 200
    assert res.headers.get("content-encoding") == "gzip"


def test_every_response_has_a_request_id(client):
    assert len(client.get("/api/health").headers["x-request-id"]) >= 16


def test_docs_and_openapi_are_off_in_production(monkeypatch):
    monkeypatch.setattr(get_settings(), "environment", "production")
    prod = TestClient(create_app())  # no lifespan: only the routing table is checked
    for path in ("/docs", "/redoc", "/openapi.json", "/api/docs"):
        assert prod.get(path).status_code == 404, path
    monkeypatch.setattr(get_settings(), "environment", "development")
    assert TestClient(create_app()).get("/openapi.json").status_code == 200


def test_json_log_line_has_request_id_and_no_extra_fields():
    from app.edge import request_id_var

    token = request_id_var.set("rid-123")
    try:
        rec = logging.LogRecord("app", logging.INFO, __file__, 1, "run %s finished", ("x",), None)
        line = json.loads(JsonFormatter().format(rec))
    finally:
        request_id_var.reset(token)
    assert line["request_id"] == "rid-123"
    assert line["severity"] == "INFO"
    assert line["message"] == "run x finished"
    assert set(line) <= {"time", "severity", "logger", "message", "request_id", "exception"}


def test_access_log_has_no_ip_query_or_user_agent(client, caplog):
    caplog.set_level(logging.INFO, logger="app.access")
    client.get("/api/health?email=alice@uni.edu", headers={"User-Agent": "secret-agent"})
    records = [r for r in caplog.records if r.name == "app.access"]
    assert records
    text = " ".join(r.getMessage() for r in records)
    assert "alice" not in text and "secret-agent" not in text and "testclient" not in text
    assert "/api/health" in text


def test_health_reports_the_render_commit(client, monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "0123456789abcdef0123456789abcdef01234567")
    assert client.get("/api/health").json()["revision"] == "0123456789ab"
