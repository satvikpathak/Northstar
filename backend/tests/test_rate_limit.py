"""Login and register limits live in the database, so they hold across instances and restarts."""

from sqlmodel import Session, select

from app.config import get_settings
from app.db import engine
from app.models import RateLimitBucket
from app.services.rate_limit import hit


def test_hit_counts_per_window_and_resets():
    with Session(engine) as s:
        # Fixed 60 s windows: now=1000 and now=1001 both fall in the window that starts at 960.
        assert [hit(s, "t", "k", limit=3, window=60, now=1000) for _ in range(3)] == [None, None, None]
        assert hit(s, "t", "k", limit=3, window=60, now=1001) == 19  # seconds until the window ends at 1020
        assert hit(s, "t", "other", limit=3, window=60, now=1001) is None
        assert hit(s, "t", "k", limit=3, window=60, now=1080) is None  # new window


def test_keys_are_hmacd_not_raw():
    with Session(engine) as s:
        hit(s, "login-email", "alice@uni.edu", limit=5, window=60, now=0)
        keys = s.exec(select(RateLimitBucket.key)).all()
    assert keys and all("alice" not in k for k in keys)


def test_two_engines_share_the_count(tmp_path):
    """Two separate engines on one database (two instances) see one counter."""
    from sqlmodel import SQLModel, create_engine

    url = f"sqlite:///{tmp_path}/shared.db"
    a, b = create_engine(url), create_engine(url)
    SQLModel.metadata.create_all(a)
    with Session(a) as sa, Session(b) as sb:
        assert hit(sa, "t", "ip", limit=2, window=60, now=0) is None
        assert hit(sb, "t", "ip", limit=2, window=60, now=0) is None
        assert hit(sa, "t", "ip", limit=2, window=60, now=0) is not None


def test_login_is_limited_per_email(client, student, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_rate_limit_email", 3)
    body = {"email": student.user.email, "password": "wrong-password"}
    codes = [client.post("/api/auth/login", json=body).status_code for _ in range(4)]
    assert codes == [401, 401, 401, 429]
    res = client.post("/api/auth/login", json=body)
    assert res.status_code == 429 and int(res.headers["retry-after"]) > 0


def test_login_is_limited_per_ip(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_rate_limit_ip", 2)
    codes = [
        client.post("/api/auth/login", json={"email": f"u{i}@x.edu", "password": "nope-nope"}).status_code
        for i in range(3)
    ]
    assert codes == [401, 401, 429]


def test_register_is_limited_per_ip(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "register_rate_limit_ip", 1)
    first = client.post(
        "/api/auth/register", json={"email": "r1@x.edu", "name": "R", "password": "password123"}
    )
    second = client.post(
        "/api/auth/register", json={"email": "r2@x.edu", "name": "R", "password": "password123"}
    )
    assert (first.status_code, second.status_code) == (201, 429)


def test_register_has_a_daily_cap_per_ip(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "register_rate_limit_ip", 100)
    monkeypatch.setattr(get_settings(), "register_rate_limit_ip_day", 2)
    codes = [
        client.post(
            "/api/auth/register", json={"email": f"d{i}@x.edu", "name": "D", "password": "password123"}
        ).status_code
        for i in range(3)
    ]
    assert codes == [201, 201, 429]


def test_agent_runs_are_limited_per_ip_across_accounts(client, make_user, make_project, monkeypatch):
    """Many throwaway accounts from one address cannot multiply the per-user run cap (protects the API
    key)."""
    monkeypatch.setattr(get_settings(), "agent_run_rate_limit_ip", 2)
    codes = []
    for i in range(3):
        actor = make_user(f"spam{i}@x.edu")
        project = make_project(actor)
        res = client.post(f"/api/projects/{project.id}/checkin", headers=actor.headers)
        codes.append(res.status_code)
    assert 429 not in codes[:2] and codes[2] == 429


def test_agent_ip_limit_ignores_reads(client, student, project, monkeypatch):
    monkeypatch.setattr(get_settings(), "agent_run_rate_limit_ip", 1)
    for _ in range(3):
        assert client.get(f"/api/projects/{project.id}/chat", headers=student.headers).status_code == 200


def test_ipv6_clients_share_a_bucket_per_64():
    """One home or server gets a whole IPv6 /64: counting each address alone would give it 2^64 budgets."""
    from app.services.rate_limit import ip_bucket

    assert (
        ip_bucket("2001:db8:1:2::1") == ip_bucket("2001:db8:1:2:ffff:ffff:ffff:fffe") == "2001:db8:1:2::/64"
    )
    assert ip_bucket("2001:db8:1:3::1") != ip_bucket("2001:db8:1:2::1")
    assert ip_bucket("203.0.113.7") == "203.0.113.7"
    assert ip_bucket("::ffff:203.0.113.7") == "203.0.113.7"
    assert ip_bucket("unknown") == "unknown"


def test_the_per_ip_agent_limit_counts_an_ipv6_64_as_one_client(client, make_user, make_project, monkeypatch):
    from app.services import rate_limit

    monkeypatch.setattr(get_settings(), "agent_run_rate_limit_ip", 1)
    addresses = iter(["2001:db8:9:9::1", "2001:db8:9:9::2"])
    monkeypatch.setattr(rate_limit, "client_ip_from_scope", lambda scope: next(addresses))
    codes = []
    for i in range(2):
        actor = make_user(f"v6-{i}@x.edu")
        res = client.post(f"/api/projects/{make_project(actor).id}/checkin", headers=actor.headers)
        codes.append(res.status_code)
    assert codes[0] != 429 and codes[1] == 429


def test_guessing_from_one_address_does_not_lock_the_owner_out(client, student, monkeypatch):
    """The strict per-account limit counts per (account, address): someone guessing a password from their
    own address must not lock the real user (another address) out with 429. A looser per-account cap over
    all addresses still stops guessing spread over many addresses."""
    from app.api import auth as auth_api
    from tests.conftest import PASSWORD

    monkeypatch.setattr(get_settings(), "auth_rate_limit_email", 3)
    monkeypatch.setattr(get_settings(), "auth_rate_limit_email_global", 5)
    attacker = {"email": student.user.email, "password": "wrong-password"}

    monkeypatch.setattr(auth_api, "client_ip", lambda request: "198.51.100.1")
    assert [client.post("/api/auth/login", json=attacker).status_code for _ in range(4)] == [
        401,
        401,
        401,
        429,
    ]

    monkeypatch.setattr(auth_api, "client_ip", lambda request: "203.0.113.9")
    owner = {"email": student.user.email, "password": PASSWORD}
    assert client.post("/api/auth/login", json=owner).status_code == 200

    # Spread over many addresses, the per-account cap (5 here) still applies.
    for i, expected in enumerate([401, 429]):
        monkeypatch.setattr(auth_api, "client_ip", lambda request, i=i: f"192.0.2.{i + 1}")
        assert client.post("/api/auth/login", json=attacker).status_code == expected


def test_ml_classify_and_insights_are_limited_per_user(client, student, other_student, project, monkeypatch):
    """The local-model endpoints share one per-user budget (local_model_rate_limit_user per window)."""
    monkeypatch.setattr(get_settings(), "local_model_rate_limit_user", 2)
    body = {"text": "plant leaf disease photos"}
    assert client.post("/api/ml/research-area", json=body, headers=student.headers).status_code != 429
    assert client.get(f"/api/projects/{project.id}/insights", headers=student.headers).status_code != 429
    over = client.post("/api/ml/task-types", json=body, headers=student.headers)
    assert over.status_code == 429 and int(over.headers["Retry-After"]) > 0
    assert client.get(f"/api/projects/{project.id}/insights", headers=student.headers).status_code == 429
    assert client.get("/api/faculty/similar-projects", headers=student.headers).status_code == 429
    # Another account has its own budget.
    assert client.post("/api/ml/research-area", json=body, headers=other_student.headers).status_code != 429
