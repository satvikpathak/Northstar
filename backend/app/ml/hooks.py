"""Keep ML rows in step with the rows they describe: delete embeddings and scores with their owner.

Mapper events fire for ORM deletes (``session.delete``). Bulk SQL deletes do not fire them, so project
erasure (``delete_project_rows``) also deletes these tables by project_id explicitly.
"""

from __future__ import annotations

from sqlalchemy import delete, event

from app.ml.models import Embedding, MLScore
from app.models import DatasetCandidate, Paper, Project, ScopeVersion, Submission

OWNER_TYPES = {DatasetCandidate: "dataset", Paper: "paper", Submission: "submission", ScopeVersion: "scope"}


def _register(model: type, owner_type: str) -> None:
    @event.listens_for(model, "after_delete")
    def _after_delete(mapper, connection, target) -> None:  # noqa: ARG001
        connection.execute(
            delete(Embedding).where(Embedding.owner_type == owner_type, Embedding.owner_id == target.id)
        )
        connection.execute(
            delete(MLScore).where(MLScore.owner_type == owner_type, MLScore.owner_id == target.id)
        )


for _model, _owner in OWNER_TYPES.items():
    _register(_model, _owner)


@event.listens_for(Project, "after_delete")
def _project_deleted(mapper, connection, target) -> None:  # noqa: ARG001
    connection.execute(delete(Embedding).where(Embedding.project_id == target.id))
    connection.execute(delete(MLScore).where(MLScore.project_id == target.id))
