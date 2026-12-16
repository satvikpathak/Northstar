"""The admin CLI: the only way to create an admin account (self-registration never can)."""

import io

import pytest
from sqlmodel import select

from app.cli import main
from app.models import Role, User


def test_create_admin_reads_the_password_from_stdin(session, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("a-long-admin-password\n"))
    assert main(["create-user", "--email", "Boss@Uni.edu", "--name", "Boss", "--role", "admin"]) == 0
    user = session.exec(select(User).where(User.email == "boss@uni.edu")).one()
    assert user.role == Role.admin and user.password_hash != "a-long-admin-password"
    assert "a-long-admin-password" not in capsys.readouterr().out


def test_short_password_is_refused(session, monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO("short\n"))
    assert main(["create-user", "--email", "x@uni.edu", "--name", "X", "--role", "admin"]) == 2
    assert session.exec(select(User)).all() == []


def test_existing_email_is_refused(session, monkeypatch, student):
    monkeypatch.setattr("sys.stdin", io.StringIO("a-long-admin-password\n"))
    assert main(["create-user", "--email", student.user.email, "--name", "X", "--role", "admin"]) == 2


def test_password_is_never_an_argument():
    with pytest.raises(SystemExit):
        main(["create-user", "--email", "x@uni.edu", "--name", "X", "--password", "p"])
