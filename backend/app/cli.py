"""Admin tasks from a shell, for the owner (never exposed over HTTP).

Create the first admin account (self-registration can never create one):

    python -m app.cli create-user --email you@uni.edu --name "You" --role admin   # asks for the password

On production run it once against the Neon URL (DATABASE_URL in the environment, see docs/DEPLOYMENT.md). The
password is read from standard input, never from the command line, so it does not end up in shell history or
process lists.
"""

from __future__ import annotations

import argparse
import getpass
import sys

from sqlmodel import Session, select

from app.auth import hash_password
from app.db import engine, init_db
from app.models import Role, User
from app.schemas import clean_line, normalize_email

MIN_PASSWORD = 12


def _read_password() -> str:
    if sys.stdin.isatty():
        return getpass.getpass("Password: ")
    return sys.stdin.readline().rstrip("\n")


def create_user(email: str, name: str, role: Role) -> int:
    password = _read_password()
    if len(password) < MIN_PASSWORD or len(password.encode()) > 72:
        print(f"error: the password must be {MIN_PASSWORD} to 72 bytes long", file=sys.stderr)
        return 2
    init_db()
    with Session(engine) as session:
        email = normalize_email(email)
        if session.exec(select(User).where(User.email == email)).first() is not None:
            print("error: an account with this email already exists", file=sys.stderr)
            return 2
        user = User(email=email, name=clean_line(name), role=role, password_hash=hash_password(password))
        session.add(user)
        session.commit()
        print(f"created {role.value} account {user.id} ({email})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-user", help="create an account; the password is read from stdin")
    create.add_argument("--email", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--role", choices=[r.value for r in Role], default=Role.admin.value)
    args = parser.parse_args(argv)
    return create_user(args.email, args.name, Role(args.role))


if __name__ == "__main__":
    sys.exit(main())
