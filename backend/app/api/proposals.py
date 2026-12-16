"""Human approval of agent proposals (scope and plan)."""

from fastapi import APIRouter, Body, Query
from sqlmodel import col, select

from app.api.deps import CurrentUser, ProjectDep, SessionDep, get_child_or_404
from app.models import Proposal
from app.schemas import ProposalAccept, ProposalApplyResult, ProposalOut
from app.services.proposals import apply_proposal, reject_proposal

router = APIRouter(prefix="/api/projects/{project_id}/proposals", tags=["proposals"])


@router.get("", response_model=list[ProposalOut])
def list_proposals(
    project: ProjectDep,
    session: SessionDep,
    status_filter: str | None = Query(default=None, alias="status"),
) -> list[Proposal]:
    query = select(Proposal).where(Proposal.project_id == project.id)
    if status_filter:
        query = query.where(Proposal.status == status_filter)
    return list(session.exec(query.order_by(col(Proposal.created_at).desc(), col(Proposal.id).desc())))


@router.post("/{proposal_id}/accept", response_model=ProposalApplyResult)
def accept_proposal(
    project: ProjectDep,
    proposal_id: int,
    session: SessionDep,
    user: CurrentUser,
    body: ProposalAccept | None = Body(default=None),
) -> dict:
    """Apply the proposal (or the edited `payload` sent in the body) and mark it accepted."""
    proposal = get_child_or_404(session, Proposal, proposal_id, project.id, "Proposal")
    return apply_proposal(session, proposal, user, body.payload if body else None)


@router.post("/{proposal_id}/reject", response_model=ProposalOut)
def reject(project: ProjectDep, proposal_id: int, session: SessionDep, user: CurrentUser) -> Proposal:
    proposal = get_child_or_404(session, Proposal, proposal_id, project.id, "Proposal")
    return reject_proposal(session, proposal, user)
