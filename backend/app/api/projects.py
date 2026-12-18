"""Projects: list, create, detail, edit, duplicate, delete, team members and nudges."""

import copy
import logging
import shutil
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, HTTPException, Response, status
from sqlalchemy import delete, func, or_, update
from sqlmodel import Session, col, select

from app.api.datasets import dataset_outs, paper_outs
from app.api.deps import CurrentUser, ProjectDep, SessionDep, get_child_or_404
from app.config import get_settings
from app.ml.models import Embedding, MLScore
from app.ml.refresh import refresh_project_ml
from app.models import (
    AgentRun,
    AgentStep,
    ChatMessage,
    Checklist,
    DatasetCandidate,
    Milestone,
    Nudge,
    Paper,
    Project,
    ProjectMember,
    Proposal,
    Review,
    Role,
    ScopeVersion,
    Submission,
    User,
    utcnow,
)
from app.schemas import (
    MemberIn,
    NudgeOut,
    NudgeUpdate,
    ProjectCreate,
    ProjectDetail,
    ProjectOut,
    ProjectSummary,
    ProjectUpdate,
    UserOut,
)
from app.services import public_demo
from app.services.progress import progress_for_projects, project_progress

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/projects", tags=["projects"])

STAFF = (Role.faculty, Role.admin)
DETAIL_NUDGE_LIMIT = 20


def visible_projects_query(user: User):
    """Projects the user may see: all for faculty/admin, otherwise owned or joined ones."""
    query = select(Project)
    if public_demo.is_demo_user(user):  # demo accounts see demo projects only, also as faculty
        return query.where(col(Project.owner_id).in_(public_demo.demo_owner_ids()))
    if user.role not in STAFF:
        joined = select(ProjectMember.project_id).where(ProjectMember.user_id == user.id)
        query = query.where(or_(Project.owner_id == user.id, col(Project.id).in_(joined)))
    return query


def open_nudge_counts(session: Session, project_ids: list[int]) -> dict[int, int]:
    if not project_ids:
        return {}
    rows = session.exec(
        select(Nudge.project_id, func.count())
        .where(col(Nudge.project_id).in_(project_ids), col(Nudge.read).is_(False))
        .group_by(Nudge.project_id)
    )
    return dict(rows.all())


def default_checklist_id(session: Session) -> int | None:
    row = session.exec(
        select(Checklist.id).order_by(col(Checklist.is_default).desc(), Checklist.id).limit(1)
    ).first()
    return row


def _check_checklist(session: Session, checklist_id: int | None) -> None:
    if checklist_id is not None and session.get(Checklist, checklist_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown checklist_id")


def _require_owner_or_staff(project: Project, user: User, action: str) -> None:
    if project.owner_id != user.id and user.role not in STAFF:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Only the project owner or staff can {action}")


def current_scope(session: Session, project_id: int) -> ScopeVersion | None:
    """The latest accepted scope version, or the latest version when none is accepted."""
    return session.exec(
        select(ScopeVersion)
        .where(ScopeVersion.project_id == project_id)
        .order_by(col(ScopeVersion.accepted).desc(), col(ScopeVersion.version).desc())
        .limit(1)
    ).first()


def latest_review(session: Session, project_id: int) -> Review | None:
    """The newest finished review, or the newest one of any status when none has finished."""
    return session.exec(
        select(Review)
        .where(Review.project_id == project_id)
        .order_by((col(Review.status) == "done").desc(), col(Review.created_at).desc(), col(Review.id).desc())
        .limit(1)
    ).first()


def build_detail(session: Session, project: Project, demo_view: bool = False) -> ProjectDetail:
    pid = project.id
    milestones = list(
        session.exec(
            select(Milestone).where(Milestone.project_id == pid).order_by(Milestone.start_date, Milestone.id)
        )
    )
    progress = project_progress(milestones)
    owner = session.get(User, project.owner_id)
    members = list(
        session.exec(
            select(User)
            .join(ProjectMember, col(ProjectMember.user_id) == col(User.id))
            .where(ProjectMember.project_id == pid)
            .order_by(User.name, User.id)
        )
    )
    checklist = session.get(Checklist, project.checklist_id) if project.checklist_id else None
    if demo_view and checklist is not None and checklist.customized:
        checklist = None  # staff edited the stock checklist: theirs, not the public demo's
    datasets = session.exec(
        select(DatasetCandidate)
        .where(DatasetCandidate.project_id == pid)
        .order_by(col(DatasetCandidate.fit_score).desc(), DatasetCandidate.id)
    )
    papers = session.exec(select(Paper).where(Paper.project_id == pid).order_by(Paper.id))
    nudges = session.exec(
        select(Nudge)
        .where(Nudge.project_id == pid)
        .order_by(col(Nudge.created_at).desc(), col(Nudge.id).desc())
        .limit(DETAIL_NUDGE_LIMIT)
    )
    proposals = session.exec(
        select(Proposal)
        .where(Proposal.project_id == pid, Proposal.status == "draft")
        .order_by(col(Proposal.created_at).desc(), col(Proposal.id).desc())
    )
    return ProjectDetail.model_validate(
        {
            **ProjectOut.model_validate(project).model_dump(),
            "progress_pct": progress.progress_pct,
            "next_milestone": progress.next_milestone,
            "owner": UserOut.model_validate(owner),
            # A demo session never sees a real account, even one added to the demo project somehow.
            "members": [
                UserOut.model_validate(m) for m in members if not demo_view or public_demo.is_demo_user(m)
            ],
            "checklist": checklist,
            "scope": current_scope(session, pid),
            "milestones": milestones,
            "datasets": dataset_outs(session, pid, list(datasets)),
            "papers": paper_outs(session, pid, list(papers)),
            "latest_review": latest_review(session, pid),
            "nudges": list(nudges),
            "pending_proposals": list(proposals),
        },
        from_attributes=True,
    )


ID_CHUNK = 500  # keeps every IN (...) list well under the database's bound-parameter limits


def _chunks(ids: list[int]) -> list[list[int]]:
    return [ids[i : i + ID_CHUNK] for i in range(0, len(ids), ID_CHUNK)]


def project_run_ids(session: Session, project_id: int) -> list[int]:
    """Every run of the project plus every run below one of them (delegated children at any depth).

    A child run normally carries its parent's project_id, but one recorded without it (or under another
    project) still belongs to this project's conversation, so it is erased with it.
    """
    ids: set[int] = set(session.exec(select(AgentRun.id).where(AgentRun.project_id == project_id)).all())
    frontier = sorted(ids)
    while frontier:
        found: set[int] = set()
        for chunk in _chunks(frontier):
            found.update(
                session.exec(select(AgentRun.id).where(col(AgentRun.parent_run_id).in_(chunk))).all()
            )
        frontier = sorted(found - ids)
        ids.update(frontier)
    return sorted(ids)


def delete_project_rows(session: Session, project: Project) -> list[str]:
    """Delete a project and everything that hangs off it, children before parents (FK-safe on Postgres).

    Runs in the caller's transaction (nothing is committed here). Returns the stored upload paths, which
    the caller removes from disk only after the commit succeeds.
    """
    pid = project.id
    # Lock the project row first (Postgres): ML writers lock the project, then the owner row, so taking the
    # project before deleting any child keeps both sides in the same order and they cannot deadlock.
    session.exec(select(Project.id).where(Project.id == pid).with_for_update())
    files = [
        path
        for path in session.exec(
            select(Submission.file_path).where(
                Submission.project_id == pid, col(Submission.file_path).is_not(None)
            )
        ).all()
        if path
    ]
    run_ids = project_run_ids(session, pid)
    for chunk in _chunks(run_ids):
        # Rows outside this project that point at one of these runs keep their own content, not the link.
        for model in (Review, Proposal, ChatMessage):
            session.exec(update(model).where(col(model.run_id).in_(chunk)).values(run_id=None))
        session.exec(delete(AgentStep).where(col(AgentStep.run_id).in_(chunk)))
        # Unlink parents first so deleting runs in any order never breaks the self-reference.
        session.exec(update(AgentRun).where(col(AgentRun.id).in_(chunk)).values(parent_run_id=None))
    for chunk in _chunks(run_ids):
        session.exec(delete(AgentRun).where(col(AgentRun.id).in_(chunk)))
    for model in (Review, Proposal, ChatMessage, Nudge, Submission):
        session.exec(delete(model).where(col(model.project_id) == pid))
    for model in (Milestone, ScopeVersion, DatasetCandidate, Paper, ProjectMember, Embedding, MLScore):
        session.exec(delete(model).where(col(model.project_id) == pid))
    session.delete(project)
    return files


def remove_project_uploads(project_id: int, files: list[str]) -> None:
    """Remove a deleted project's uploaded files and its upload directory (best effort)."""
    for path in files:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            log.warning("Could not remove upload %s of deleted project %s", path, project_id)
    shutil.rmtree(Path(get_settings().upload_dir) / str(project_id), ignore_errors=True)


@router.get("", response_model=list[ProjectSummary])
def list_projects(session: SessionDep, user: CurrentUser) -> list[ProjectSummary]:
    projects = list(session.exec(visible_projects_query(user).order_by(Project.deadline, Project.id)))
    ids = [p.id for p in projects]
    progress = progress_for_projects(session, ids)
    nudges = open_nudge_counts(session, ids)
    return [
        ProjectSummary(
            id=p.id,
            owner_id=p.owner_id,
            title=p.title,
            course=p.course,
            status=p.status,
            health=p.health,
            start_date=p.start_date,
            deadline=p.deadline,
            progress_pct=progress[p.id].progress_pct,
            next_milestone=progress[p.id].next_milestone,
            open_nudges=nudges.get(p.id, 0),
        )
        for p in projects
    ]


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(
    body: ProjectCreate, session: SessionDep, user: CurrentUser, background: BackgroundTasks
) -> Project:
    _check_checklist(session, body.checklist_id)
    data = body.model_dump()
    if data["checklist_id"] is None:
        data["checklist_id"] = default_checklist_id(session)
    project = Project(owner_id=user.id, **data)
    session.add(project)
    session.commit()
    session.refresh(project)
    background.add_task(refresh_project_ml, project.id)  # its embedding, for similar-project detection
    return project


COPY_SUFFIX = " (copy)"
TITLE_MAX = 200  # ProjectCreate.title max_length


def _copy_title(title: str) -> str:
    """The original title plus " (copy)", the title cut so the whole fits TITLE_MAX characters."""
    return title[: TITLE_MAX - len(COPY_SUFFIX)].rstrip() + COPY_SUFFIX


def _clone_fields(row, *exclude: str) -> dict:
    """A deep copy of a row's column values without its id, its project_id and any field named in exclude."""
    skip = {"id", "project_id", *exclude}
    return {name: copy.deepcopy(getattr(row, name)) for name in type(row).model_fields if name not in skip}


@router.post("/{project_id}/duplicate", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def duplicate_project(
    project: ProjectDep, session: SessionDep, user: CurrentUser, background: BackgroundTasks
) -> Project:
    """Copy a project the caller can see into a new one the caller owns.

    Copies the project fields, its current scope (as version 1), milestones, datasets and papers. Members,
    chat, agent runs, reviews, submissions, uploads, nudges, proposals and ML rows stay with the original.
    """
    source_id = project.id
    dup = Project(
        **_clone_fields(
            project, "owner_id", "title", "health", "last_checkin_at", "created_at", "updated_at"
        ),
        owner_id=user.id,
        title=_copy_title(project.title),
    )
    session.add(dup)
    session.flush()  # the new id, inside the same transaction
    scope = current_scope(session, source_id)
    if scope is not None:
        session.add(ScopeVersion(**_clone_fields(scope, "version"), project_id=dup.id, version=1))
    for model in (Milestone, DatasetCandidate, Paper):
        rows = session.exec(select(model).where(model.project_id == source_id).order_by(model.id)).all()
        session.add_all([model(**_clone_fields(row), project_id=dup.id) for row in rows])
    session.commit()  # one transaction: the copy appears with all its rows or not at all
    session.refresh(dup)
    background.add_task(refresh_project_ml, dup.id)  # its embedding, for similar-project detection
    return dup


@router.get("/{project_id}", response_model=ProjectDetail)
def get_project(project: ProjectDep, session: SessionDep, user: CurrentUser) -> ProjectDetail:
    return build_detail(session, project, demo_view=public_demo.is_demo_user(user))


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(
    project: ProjectDep, body: ProjectUpdate, session: SessionDep, background: BackgroundTasks
) -> Project:
    changes = body.model_dump(exclude_unset=True)
    for required in ("title", "idea", "start_date", "deadline", "team_size", "weekly_hours", "status"):
        if required in changes and changes[required] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{required} cannot be null")
    for optional_text in ("course", "domain"):
        if optional_text in changes and changes[optional_text] is None:
            changes[optional_text] = ""
    if "checklist_id" in changes:
        _check_checklist(session, changes["checklist_id"])
    start = changes.get("start_date", project.start_date)
    deadline = changes.get("deadline", project.deadline)
    if deadline <= start:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "deadline must be after start_date")
    for field, value in changes.items():
        if field in ("title", "idea"):
            value = value.strip()
            if not value:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field} must not be blank")
        setattr(project, field, value)
    project.updated_at = utcnow()
    session.add(project)
    session.commit()
    session.refresh(project)
    background.add_task(refresh_project_ml, project.id)  # the idea or title may have changed
    return project


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project: ProjectDep, session: SessionDep, user: CurrentUser) -> Response:
    if project.owner_id != user.id and user.role != Role.admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the project owner or an admin can delete it")
    project_id = project.id
    files = delete_project_rows(session, project)
    session.commit()  # one transaction: either every row goes or none does
    remove_project_uploads(project_id, files)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- members


@router.post("/{project_id}/members", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def add_member(project: ProjectDep, body: MemberIn, session: SessionDep, user: CurrentUser) -> User:
    _require_owner_or_staff(project, user, "add members")
    new_member = session.exec(select(User).where(User.email == body.email)).first()
    if new_member is None or public_demo.is_demo_user(new_member):  # demo accounts join no real project
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No user with that email; ask them to register first")
    already = new_member.id == project.owner_id or session.get(ProjectMember, (project.id, new_member.id))
    if already:
        raise HTTPException(status.HTTP_409_CONFLICT, "User is already on this project")
    session.add(ProjectMember(project_id=project.id, user_id=new_member.id))
    session.commit()
    return new_member


@router.delete("/{project_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(project: ProjectDep, user_id: int, session: SessionDep, user: CurrentUser) -> Response:
    if user_id != user.id:  # anyone may leave; removing others needs owner or staff
        _require_owner_or_staff(project, user, "remove members")
    member = session.get(ProjectMember, (project.id, user_id))
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    session.delete(member)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- nudges


@router.get("/{project_id}/nudges", response_model=list[NudgeOut])
def list_nudges(project: ProjectDep, session: SessionDep, unread: bool = False) -> list[Nudge]:
    query = select(Nudge).where(Nudge.project_id == project.id)
    if unread:
        query = query.where(col(Nudge.read).is_(False))
    return list(session.exec(query.order_by(col(Nudge.created_at).desc(), col(Nudge.id).desc())))


@router.patch("/{project_id}/nudges/{nudge_id}", response_model=NudgeOut)
def update_nudge(project: ProjectDep, nudge_id: int, body: NudgeUpdate, session: SessionDep) -> Nudge:
    nudge = get_child_or_404(session, Nudge, nudge_id, project.id, "Nudge")
    nudge.read = body.read
    session.add(nudge)
    session.commit()
    session.refresh(nudge)
    return nudge
