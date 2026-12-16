"""Dataset candidates and papers found by the Dataset Scout (the team shortlists or removes them)."""

from fastapi import APIRouter, BackgroundTasks, Query, Response, status
from sqlmodel import Session, col, select

from app.api.deps import ProjectDep, SessionDep, get_child_or_404
from app.ml.refresh import refresh_project_ml
from app.ml.service import ml_fit_scores, scores_stale
from app.models import DatasetCandidate, Paper
from app.schemas import DatasetOut, DatasetUpdate, PaperOut

router = APIRouter(prefix="/api/projects/{project_id}", tags=["datasets"])


def dataset_outs(session: Session, project_id: int, rows: list[DatasetCandidate]) -> list[DatasetOut]:
    """Datasets with ``score_source``: "ml" only when the stored ML score is the number shown."""
    fits = ml_fit_scores(session, project_id)
    out = []
    for row in rows:
        ml = fits.get(("dataset", row.id))  # type: ignore[arg-type]
        source = "ml" if ml is not None and int(ml) == row.fit_score else "agent_estimate"
        out.append(DatasetOut.model_validate(row).model_copy(update={"score_source": source}))
    return out


def paper_outs(session: Session, project_id: int, rows: list[Paper]) -> list[PaperOut]:
    """Papers with ``score_source`` "ml" when the reranker scored them (papers carry no agent score)."""
    fits = ml_fit_scores(session, project_id)
    return [
        PaperOut.model_validate(row).model_copy(
            update={"score_source": "ml" if ("paper", row.id) in fits else None}
        )
        for row in rows
    ]


@router.get("/datasets", response_model=list[DatasetOut])
def list_datasets(
    project: ProjectDep,
    session: SessionDep,
    background: BackgroundTasks,
    status_filter: str | None = Query(default=None, alias="status"),
) -> list[DatasetOut]:
    if scores_stale(session, project):  # fit scores from older inputs: recompute after this response
        background.add_task(refresh_project_ml, project.id)
    query = select(DatasetCandidate).where(DatasetCandidate.project_id == project.id)
    if status_filter:
        query = query.where(DatasetCandidate.status == status_filter)
    rows = list(session.exec(query.order_by(col(DatasetCandidate.fit_score).desc(), DatasetCandidate.id)))
    return dataset_outs(session, project.id, rows)


@router.patch("/datasets/{dataset_id}", response_model=DatasetOut)
def update_dataset(
    project: ProjectDep, dataset_id: int, body: DatasetUpdate, session: SessionDep
) -> DatasetOut:
    dataset = get_child_or_404(session, DatasetCandidate, dataset_id, project.id, "Dataset")
    dataset.status = body.status
    session.add(dataset)
    session.commit()
    session.refresh(dataset)
    return dataset_outs(session, project.id, [dataset])[0]


@router.delete("/datasets/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dataset(
    project: ProjectDep, dataset_id: int, session: SessionDep, background: BackgroundTasks
) -> Response:
    session.delete(get_child_or_404(session, DatasetCandidate, dataset_id, project.id, "Dataset"))
    session.commit()
    background.add_task(refresh_project_ml, project.id)  # the remaining candidates are ranked anew
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/papers", response_model=list[PaperOut])
def list_papers(project: ProjectDep, session: SessionDep) -> list[PaperOut]:
    query = select(Paper).where(Paper.project_id == project.id)
    rows = list(session.exec(query.order_by(col(Paper.year).desc().nulls_last(), Paper.id)))
    return paper_outs(session, project.id, rows)


@router.delete("/papers/{paper_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_paper(
    project: ProjectDep, paper_id: int, session: SessionDep, background: BackgroundTasks
) -> Response:
    session.delete(get_child_or_404(session, Paper, paper_id, project.id, "Paper"))
    session.commit()
    background.add_task(refresh_project_ml, project.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
