"""Checklists (review rubrics): readable by everyone signed in, edited by faculty and admins."""

from fastapi import APIRouter, HTTPException, Response, status
from sqlmodel import Session, col, select, update

from app.api.deps import AdminUser, CurrentUser, SessionDep, StaffUser
from app.models import Checklist, Project, Review, User, utcnow
from app.schemas import ChecklistIn, ChecklistOut
from app.services import public_demo

router = APIRouter(prefix="/api/checklists", tags=["checklists"])


def _demo_may_see(session: Session, user: User, checklist: Checklist) -> bool:
    """Demo accounts see the stock checklists and the one their project uses, never staff-made rubrics."""
    if not public_demo.is_demo_user(user) or not checklist.customized:
        return True
    used = select(Project.checklist_id).where(col(Project.owner_id).in_(public_demo.demo_owner_ids()))
    return checklist.id in set(session.exec(used).all())


def _get_or_404(session: Session, checklist_id: int, user: User | None = None) -> Checklist:
    checklist = session.get(Checklist, checklist_id)
    if checklist is None or (user is not None and not _demo_may_see(session, user, checklist)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Checklist not found")
    return checklist


def _ensure_slug_free(session: Session, slug: str, own_id: int | None = None) -> None:
    other = session.exec(select(Checklist).where(Checklist.slug == slug)).first()
    if other is not None and other.id != own_id:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A checklist with slug '{slug}' already exists")


def _apply(session: Session, checklist: Checklist, body: ChecklistIn) -> None:
    checklist.slug = body.slug
    checklist.name = body.name
    checklist.description = body.description
    checklist.items = [item.model_dump() for item in body.items]
    checklist.is_default = body.is_default
    checklist.customized = True
    checklist.updated_at = utcnow()
    if body.is_default:  # only one default checklist at a time
        session.exec(
            update(Checklist)
            .where(col(Checklist.id) != checklist.id, col(Checklist.is_default).is_(True))
            .values(is_default=False)
        )


@router.get("", response_model=list[ChecklistOut])
def list_checklists(session: SessionDep, user: CurrentUser) -> list[Checklist]:
    rows = session.exec(
        select(Checklist).order_by(col(Checklist.is_default).desc(), Checklist.name, Checklist.id)
    )
    return [c for c in rows if _demo_may_see(session, user, c)]


@router.get("/{checklist_id}", response_model=ChecklistOut)
def get_checklist(checklist_id: int, session: SessionDep, user: CurrentUser) -> Checklist:
    return _get_or_404(session, checklist_id, user)


@router.post("", response_model=ChecklistOut, status_code=status.HTTP_201_CREATED)
def create_checklist(body: ChecklistIn, session: SessionDep, _: StaffUser) -> Checklist:
    _ensure_slug_free(session, body.slug)
    checklist = Checklist(slug=body.slug, name=body.name)
    session.add(checklist)
    session.flush()  # assigns the id used by the is_default update
    _apply(session, checklist, body)
    session.commit()
    session.refresh(checklist)
    return checklist


@router.put("/{checklist_id}", response_model=ChecklistOut)
def update_checklist(checklist_id: int, body: ChecklistIn, session: SessionDep, _: StaffUser) -> Checklist:
    checklist = _get_or_404(session, checklist_id)
    _ensure_slug_free(session, body.slug, own_id=checklist.id)
    _apply(session, checklist, body)
    session.add(checklist)
    session.commit()
    session.refresh(checklist)
    return checklist


@router.delete("/{checklist_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_checklist(checklist_id: int, session: SessionDep, _: AdminUser) -> Response:
    checklist = _get_or_404(session, checklist_id)
    in_use = session.exec(select(Review.id).where(Review.checklist_id == checklist.id).limit(1)).first()
    if in_use is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Checklist is used by existing reviews and cannot be deleted"
        )
    # Projects that used it fall back to the default checklist.
    session.exec(update(Project).where(col(Project.checklist_id) == checklist.id).values(checklist_id=None))
    session.delete(checklist)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
