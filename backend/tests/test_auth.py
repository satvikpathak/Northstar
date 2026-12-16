import pytest

from app.models import Role
from tests.conftest import PASSWORD


def _register(client, **overrides):
    body = {"email": "New.Student@Uni.edu", "name": "New Student", "password": "secret-pass"} | overrides
    return client.post("/api/auth/register", json=body)


def test_register_student_returns_token_and_user(client):
    res = _register(client)
    assert res.status_code == 201
    body = res.json()
    assert body["token"]
    assert body["user"]["email"] == "new.student@uni.edu"  # normalised
    assert body["user"]["role"] == "student"
    assert "password_hash" not in body["user"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.status_code == 200
    assert me.json() == body["user"]


def test_register_duplicate_email_conflicts(client):
    assert _register(client).status_code == 201
    res = _register(client, email="new.student@uni.edu")
    assert res.status_code == 409


def test_register_faculty_requires_invite_code(client):
    assert _register(client, role="faculty").status_code == 403
    assert _register(client, role="faculty", invite_code="wrong").status_code == 403
    res = _register(client, role="faculty", invite_code="faculty-demo")
    assert res.status_code == 201
    assert res.json()["user"]["role"] == "faculty"


def test_register_admin_is_forbidden(client):
    assert _register(client, role="admin").status_code == 403


def test_register_validation(client):
    assert _register(client, email="not-an-email").status_code == 422
    assert _register(client, password="short").status_code == 422
    assert _register(client, name="   ").status_code == 422
    assert _register(client, role="superuser").status_code == 422


def test_login_success_and_failures(client, student):
    res = client.post("/api/auth/login", json={"email": "ALICE@uni.edu", "password": PASSWORD})
    assert res.status_code == 200
    assert res.json()["user"]["id"] == student.id

    bad = client.post("/api/auth/login", json={"email": "alice@uni.edu", "password": "nope-nope"})
    assert bad.status_code == 401
    unknown = client.post("/api/auth/login", json={"email": "ghost@uni.edu", "password": PASSWORD})
    assert unknown.status_code == 401


def test_me_requires_valid_token(client, faculty):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401
    res = client.get("/api/auth/me", headers=faculty.headers)
    assert res.status_code == 200
    assert res.json()["role"] == Role.faculty.value


def test_password_over_bcrypt_limit_is_rejected(client):
    assert _register(client, password="é" * 37).status_code == 422  # 74 bytes


def test_demo_invite_code_is_refused_in_production(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "environment", "production")
    assert _register(client, role="faculty", invite_code="faculty-demo").status_code == 403
    monkeypatch.setattr(get_settings(), "faculty_invite_code", "a-real-secret")
    assert _register(client, role="faculty", invite_code="a-real-secret").status_code == 201


@pytest.mark.parametrize(
    "email", ["ali\x00ce@uni.edu", "alice@uni.edu\x00", "ali\x1bce@uni.edu", "alice@u\x7fni.edu"]
)
def test_control_characters_in_an_email_are_refused(client, email):
    """Each variant would get its own per-account rate-limit key while Postgres (NULs dropped) still finds
    alice: a way around the per-account login limit. They are not valid addresses, so they are refused."""
    assert client.post("/api/auth/login", json={"email": email, "password": "x" * 8}).status_code == 422
    body = {"email": email, "name": "A", "password": "password123"}
    assert client.post("/api/auth/register", json=body).status_code == 422
