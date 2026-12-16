"""Seed data: checklists from YAML (always) and a demo workspace (SEED_DEMO on and an empty DB)."""

from __future__ import annotations

import logging
from pathlib import Path

import yaml
from sqlalchemy import inspect, text
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, col, select

from app.models import Checklist, utcnow
from app.schemas import ChecklistIn
from app.seeds.demo import seed_demo

__all__ = ["load_checklist_files", "seed_checklists", "seed_demo"]

log = logging.getLogger(__name__)

CHECKLIST_DIR = Path(__file__).parent / "checklists"


def load_checklist_files(directory: Path = CHECKLIST_DIR) -> list[ChecklistIn]:
    """Parse and validate every checklist YAML file (same rules as the API)."""
    checklists = []
    for path in sorted(directory.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        checklists.append(ChecklistIn.model_validate(data))
    return checklists


def ensure_checklist_columns(session: Session) -> None:
    """Add `checklist.customized` to databases created before the column existed (create_all skips it)."""
    bind = session.get_bind()
    columns = {c["name"] for c in inspect(bind).get_columns("checklist")}
    if "customized" in columns:
        return
    # IF NOT EXISTS on Postgres, and a duplicate-column error ignored on SQLite, so two processes
    # starting at once cannot fail each other.
    if_not_exists = "IF NOT EXISTS " if bind.dialect.name == "postgresql" else ""
    try:
        session.exec(
            text(f"ALTER TABLE checklist ADD COLUMN {if_not_exists}customized BOOLEAN NOT NULL DEFAULT FALSE")
        )
        session.commit()
        log.info("Added checklist.customized column")
    except OperationalError as exc:
        session.rollback()
        if "duplicate column" not in str(exc).lower():
            raise


def seed_checklists(session: Session, directory: Path = CHECKLIST_DIR) -> int:
    """Insert or update the YAML checklists by slug. Safe to run on every start.

    A checklist edited through the API is marked `customized` and is never overwritten here, and a YAML
    default never replaces a default chosen in the app, so changes made live survive a restart.
    Returns the number of rows inserted or updated.
    """
    ensure_checklist_columns(session)
    changed = 0
    for spec in load_checklist_files(directory):
        items = [item.model_dump() for item in spec.items]
        row = session.exec(select(Checklist).where(Checklist.slug == spec.slug)).first()
        # Never take the default away from a checklist someone chose as default in the app.
        other_default = session.exec(
            select(Checklist.id).where(col(Checklist.is_default).is_(True), Checklist.slug != spec.slug)
        ).first()
        # Keep exactly one default: the YAML one only when none is set, and keep a row's own default.
        is_default = other_default is None and (spec.is_default or (row is not None and row.is_default))
        if row is None:
            row = Checklist(
                slug=spec.slug,
                name=spec.name,
                description=spec.description,
                items=items,
                is_default=is_default,
            )
            session.add(row)
            changed += 1
        elif not row.customized and (
            row.name,
            row.description,
            row.items,
            row.is_default,
        ) != (spec.name, spec.description, items, is_default):
            row.name, row.description, row.items, row.is_default = (
                spec.name,
                spec.description,
                items,
                is_default,
            )
            row.updated_at = utcnow()
            session.add(row)
            changed += 1
    session.commit()
    if changed:
        log.info("Seeded %d checklist(s)", changed)
    return changed
