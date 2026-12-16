"""Seed data: checklists from YAML (always) and a demo workspace (SEED_DEMO on and an empty DB)."""

from __future__ import annotations

import logging
from pathlib import Path

import yaml
from sqlalchemy import inspect, text
from sqlmodel import Session, select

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
    if "customized" not in columns:
        session.exec(text("ALTER TABLE checklist ADD COLUMN customized BOOLEAN NOT NULL DEFAULT FALSE"))
        session.commit()
        log.info("Added checklist.customized column")


def seed_checklists(session: Session, directory: Path = CHECKLIST_DIR) -> int:
    """Insert or update the YAML checklists by slug. Safe to run on every start.

    A checklist edited through the API is marked `customized` and is never overwritten here, so a change
    made live in the Admin page survives a restart. Returns the number of rows inserted or updated.
    """
    ensure_checklist_columns(session)
    changed = 0
    for spec in load_checklist_files(directory):
        items = [item.model_dump() for item in spec.items]
        row = session.exec(select(Checklist).where(Checklist.slug == spec.slug)).first()
        if row is None:
            row = Checklist(
                slug=spec.slug,
                name=spec.name,
                description=spec.description,
                items=items,
                is_default=spec.is_default,
            )
            session.add(row)
            changed += 1
        elif not row.customized and (
            row.name,
            row.description,
            row.items,
            row.is_default,
        ) != (spec.name, spec.description, items, spec.is_default):
            row.name, row.description, row.items, row.is_default = (
                spec.name,
                spec.description,
                items,
                spec.is_default,
            )
            row.updated_at = utcnow()
            session.add(row)
            changed += 1
    session.commit()
    if changed:
        log.info("Seeded %d checklist(s)", changed)
    return changed
