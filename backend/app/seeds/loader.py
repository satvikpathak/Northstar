"""Seed data: checklists from YAML (always) and a demo workspace (SEED_DEMO on and an empty DB)."""

from __future__ import annotations

import logging
from pathlib import Path

import yaml
from sqlalchemy import inspect, text
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, col, select

from app.models import Checklist, Milestone, Project, Review, utcnow
from app.schemas import ChecklistIn
from app.seeds.demo import seed_demo

__all__ = ["load_checklist_files", "rename_legacy_checklists", "seed_checklists", "seed_demo"]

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


# Checklists renamed when the app stopped being tied to one course: old slug -> (new slug, old item-id prefix,
# new item-id prefix; both None when the ids did not change).
LEGACY_CHECKLISTS: dict[str, tuple[str, str | None, str | None]] = {
    "nndl-lab-guidelines": ("ai-ml-essentials", "nndl-", "ess-"),
    "p29-agentic-ai": ("agentic-ai", None, None),
}


def _rename_id(value: object, old: str, new: str) -> object:
    return new + value[len(old) :] if isinstance(value, str) and value.startswith(old) else value


def rename_legacy_checklists(session: Session) -> list[str]:
    """Move rows seeded under an old slug to the new slug, so seeding updates them instead of adding a copy.

    The row keeps its id, so projects, reviews and milestones still point at it. When its item ids changed
    and the row was not edited in the app, the ids are renamed in the row, in its reviews and in the
    milestones of projects that use it, so past reviews keep matching the checklist. An edited row keeps its
    own items and ids.
    Idempotent; skipped when a row with the new slug already exists. The caller commits.
    """
    renamed = []
    for old_slug, (new_slug, old_prefix, new_prefix) in LEGACY_CHECKLISTS.items():
        row = session.exec(select(Checklist).where(Checklist.slug == old_slug)).first()
        if row is None or session.exec(select(Checklist.id).where(Checklist.slug == new_slug)).first():
            continue
        row.slug = new_slug
        row.updated_at = utcnow()
        if old_prefix and new_prefix and not row.customized:
            row.items = [
                {**item, "id": _rename_id(item.get("id"), old_prefix, new_prefix)} for item in row.items or []
            ]
            for review in session.exec(select(Review).where(Review.checklist_id == row.id)).all():
                review.items = [
                    {**item, "item_id": _rename_id(item.get("item_id"), old_prefix, new_prefix)}
                    for item in review.items or []
                ]
                session.add(review)
            projects = select(Project.id).where(Project.checklist_id == row.id)
            for milestone in session.exec(
                select(Milestone).where(col(Milestone.project_id).in_(projects))
            ).all():
                old_ids = list(milestone.checklist_item_ids or [])
                ids = [_rename_id(i, old_prefix, new_prefix) for i in old_ids]
                if ids != old_ids:
                    milestone.checklist_item_ids = ids
                    session.add(milestone)
        session.add(row)
        renamed.append(f"{old_slug} -> {new_slug}")
        log.info("Renamed checklist %s to %s", old_slug, new_slug)
    return renamed


def seed_checklists(session: Session, directory: Path = CHECKLIST_DIR) -> int:
    """Insert or update the YAML checklists by slug. Safe to run on every start.

    A checklist edited through the API is marked `customized` and is never overwritten here, and a YAML
    default never replaces a default chosen in the app, so changes made live survive a restart.
    Returns the number of rows inserted or updated.
    """
    ensure_checklist_columns(session)
    rename_legacy_checklists(session)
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
