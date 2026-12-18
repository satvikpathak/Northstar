"""Faculty dashboard: every project at a glance (aggregated with grouped queries, no per-project queries)."""

from fastapi import APIRouter
from sqlalchemy import func
from sqlmodel import col, select

from app.api.deps import SessionDep, StaffUser
from app.api.projects import open_nudge_counts
from app.models import AgentRun, Project, ProjectMember, Proposal, Review, User
from app.schemas import FacultyOverviewRow, LastReviewBrief, UserOut
from app.services import public_demo
from app.services.progress import progress_for_projects

router = APIRouter(prefix="/api/faculty", tags=["faculty"])


@router.get("/overview", response_model=list[FacultyOverviewRow])
def overview(session: SessionDep, user: StaffUser) -> list[FacultyOverviewRow]:
    query = select(Project)
    if public_demo.is_demo_user(user):  # the demo faculty sees the demo projects only
        query = query.where(col(Project.owner_id).in_(public_demo.demo_owner_ids()))
    projects = list(session.exec(query.order_by(Project.deadline, Project.id)))
    ids = [p.id for p in projects]
    if not ids:
        return []

    owners = {
        u.id: u for u in session.exec(select(User).where(col(User.id).in_({p.owner_id for p in projects})))
    }
    member_counts = dict(
        session.exec(
            select(ProjectMember.project_id, func.count())
            .where(col(ProjectMember.project_id).in_(ids))
            .group_by(ProjectMember.project_id)
        ).all()
    )
    pending = dict(
        session.exec(
            select(Proposal.project_id, func.count())
            .where(col(Proposal.project_id).in_(ids), Proposal.status == "draft")
            .group_by(Proposal.project_id)
        ).all()
    )
    runs = {
        row[0]: (row[1], row[2])
        for row in session.exec(
            select(AgentRun.project_id, func.count(), func.coalesce(func.sum(AgentRun.cost_usd), 0.0))
            .where(col(AgentRun.project_id).in_(ids))
            .group_by(AgentRun.project_id)
        )
    }
    # Newest finished review per project (same order as the project detail), via a window function.
    ranked = (
        select(
            Review.id,
            func.row_number()
            .over(
                partition_by=Review.project_id,
                order_by=(col(Review.created_at).desc(), col(Review.id).desc()),
            )
            .label("rank"),
        )
        .where(col(Review.project_id).in_(ids), Review.status == "done")
        .subquery()
    )
    latest_ids = select(ranked.c.id).where(ranked.c.rank == 1)
    last_reviews = {
        r.project_id: r for r in session.exec(select(Review).where(col(Review.id).in_(latest_ids)))
    }
    progress = progress_for_projects(session, ids)
    nudges = open_nudge_counts(session, ids)

    rows = []
    for p in projects:
        review = last_reviews.get(p.id)
        run_count, run_cost = runs.get(p.id, (0, 0.0))
        rows.append(
            FacultyOverviewRow(
                id=p.id,
                title=p.title,
                course=p.course,
                owner=UserOut.model_validate(owners[p.owner_id]),
                team_size=p.team_size,
                member_count=member_counts.get(p.id, 0) + 1,  # the owner counts as a member
                status=p.status,
                health=p.health,
                start_date=p.start_date,
                deadline=p.deadline,
                progress_pct=progress[p.id].progress_pct,
                next_milestone=progress[p.id].next_milestone,
                open_nudges=nudges.get(p.id, 0),
                pending_proposals=pending.get(p.id, 0),
                last_review=LastReviewBrief.model_validate(review, from_attributes=True) if review else None,
                last_review_score=review.overall_score if review else None,
                runs_count=run_count,
                runs_cost_usd=round(float(run_cost), 4),
                last_checkin_at=p.last_checkin_at,
            )
        )
    return rows
