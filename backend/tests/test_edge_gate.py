"""Origin lock: with EDGE_SECRET set, only requests that carry it (added by the Cloudflare Worker) are
served."""

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.edge import EDGE_HEADER, client_ip_from_scope, secret_matches
from app.main import app

SECRET = "e" * 48


@pytest.fixture
def gated(monkeypatch):
    monkeypatch.setattr(get_settings(), "edge_secret", SECRET)
    with TestClient(app) as c:
        yield c


def test_without_secret_configured_everything_is_served(client):
    assert client.get("/api/auth/me").status_code == 401  # reaches the route (no gate in dev/test)


@pytest.mark.parametrize(
    "headers", [{}, {EDGE_HEADER: "wrong"}, {EDGE_HEADER: SECRET[:-1]}, {EDGE_HEADER: ""}]
)
def test_missing_or_wrong_secret_is_refused_before_any_route(gated, headers):
    res = gated.get("/api/auth/me", headers=headers)
    assert res.status_code == 403
    assert res.json() == {"detail": "Forbidden"}
    assert res.headers["cache-control"] == "no-store"
    assert res.headers.get("x-request-id")


def test_right_secret_reaches_the_route(gated):
    assert gated.get("/api/auth/me", headers={EDGE_HEADER: SECRET}).status_code == 401


@pytest.mark.parametrize(
    "path", ["/api/health/", "/api/health/x", "/api/healthz", "/api/ready", "/docs", "/openapi.json", "/"]
)
def test_only_exact_health_is_exempt(gated, path):
    assert gated.get(path).status_code == 403


def test_exact_health_is_exempt(gated):
    res = gated.get("/api/health")
    assert res.status_code == 200
    assert res.json()["edge"] is False
    assert gated.get("/api/health", headers={EDGE_HEADER: SECRET}).json()["edge"] is True


def test_post_without_secret_is_refused(gated):
    res = gated.post("/api/auth/login", json={"email": "a@b.c", "password": "x"})
    assert res.status_code == 403


def test_secret_compare_is_constant_time_style():
    assert secret_matches(SECRET, SECRET)
    assert not secret_matches(None, SECRET)
    assert not secret_matches(SECRET, "")
    assert not secret_matches(SECRET + "x", SECRET)


def _scope(headers: dict[str, str], via_edge: bool, client=("10.1.2.3", 5000)):
    return {
        "type": "http",
        "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
        "client": client,
        "state": {"via_edge": via_edge},
    }


def test_client_ip_header_is_trusted_only_with_the_edge_secret():
    hdr = {"x-pp-client-ip": "203.0.113.9"}
    assert client_ip_from_scope(_scope(hdr, via_edge=True)) == "203.0.113.9"
    assert client_ip_from_scope(_scope(hdr, via_edge=False)) == "10.1.2.3"
    assert client_ip_from_scope(_scope({"x-pp-client-ip": "not-an-ip"}, via_edge=True)) == "10.1.2.3"
    assert client_ip_from_scope(_scope({}, via_edge=False, client=None)) == "unknown"


def test_request_id_comes_from_the_edge_only(gated):
    rid = "0123456789abcdef0123456789abcdef"
    via = gated.get("/api/health", headers={EDGE_HEADER: SECRET, "x-request-id": rid})
    assert via.headers["x-request-id"] == rid
    spoofed = gated.get("/api/health", headers={"x-request-id": rid})
    assert spoofed.headers["x-request-id"] != rid
    junk = gated.get("/api/health", headers={EDGE_HEADER: SECRET, "x-request-id": "a\x01b" * 50})
    assert junk.headers["x-request-id"] != "a\x01b" * 50
