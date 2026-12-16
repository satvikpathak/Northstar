"""Start-up warm-up of the embedding model and background indexing of uploads.

While the model is loading, requests do not wait for it: evidence search falls back to BM25 with a flag,
the checklist prior is left out with a note, insights answer 503 with Retry-After, agent saves skip the
rescore. After an upload the submission is embedded by a background task and shows its index status."""

import threading

import pytest
from sqlmodel import Session, func, select

from app.agents.tools.registry import get_tool
from app.config import get_settings
from app.db import engine
from app.ml import warmup
from app.ml.encoder import HashEncoder, set_encoder
from app.ml.models import Embedding
from app.models import Submission

from ..agents.conftest import checklist, ctx_for  # noqa: F401  (checklist is a fixture)

TEXT = (
    "[page 1]\\nIntroduction\\nWe classify the sentiment of Amazon product reviews.\\n"
    "[page 2]\\nDataset\\nWe use the IMDB dataset of 50,000 movie reviews from Hugging Face.\\n"
)


@pytest.fixture
def loading(monkeypatch):
    """The warm-up has started but the model is not loaded yet; requests do not wait."""
    warmup.reset_warmup()
    monkeypatch.setattr(warmup, "_started", True)
    monkeypatch.setattr(get_settings(), "ml_model_wait_seconds", 0.0)
    monkeypatch.setattr(get_settings(), "ml_background_wait_seconds", 0.0)
    yield
    warmup.reset_warmup()


def _embeddings() -> int:
    with Session(engine) as db:
        return db.exec(select(func.count()).select_from(Embedding)).one()


def _submission(session, project) -> Submission:
    sub = Submission(project_id=project.id, kind="text", stage="proposal", title="Report", text=TEXT)
    session.add(sub)
    session.commit()
    session.refresh(sub)
    return sub


def test_warmup_reports_loading_then_ready():
    gate = threading.Event()

    class SlowEncoder(HashEncoder):
        def warm(self):
            gate.wait(5)

    warmup.reset_warmup()
    set_encoder(SlowEncoder())
    try:
        warmup.start_warmup()
        assert warmup.model_status() == "loading"
        assert warmup.wait_for_model(0.05) is False
        gate.set()
        assert warmup.wait_for_model(5) is True
        assert warmup.model_status() == "ready"
    finally:
        set_encoder(None)
        warmup.reset_warmup()


def test_warmup_failure_is_reported():
    class BrokenEncoder(HashEncoder):
        def warm(self):
            raise RuntimeError("model file missing")

    warmup.reset_warmup()
    set_encoder(BrokenEncoder())
    try:
        warmup.start_warmup()
        assert warmup.wait_for_model(5) is False
        assert warmup.model_status() == "failed"
    finally:
        set_encoder(None)
        warmup.reset_warmup()


async def test_find_evidence_falls_back_to_bm25_while_loading(session, project, loading):
    sub = _submission(session, project)
    ctx = ctx_for(session, project, "reviewer", submission_id=sub.id)
    out = await get_tool("find_evidence").handler(ctx, {"query": "IMDB movie reviews dataset"})
    assert out.output["retrieval"] == "bm25_only" and "still loading" in out.output["note"]
    assert out.output["results"] and out.output["results"][0]["bm25"] > 0
    assert _embeddings() == 0  # nothing encoded or stored while loading

    warmup.reset_warmup()  # the model is ready now
    out = await get_tool("find_evidence").handler(ctx, {"query": "IMDB movie reviews dataset"})
    assert out.output["retrieval"] == "hybrid" and "note" not in out.output


async def test_checklist_has_no_prior_but_a_note_while_loading(session, project, checklist, loading):  # noqa: F811
    sub = _submission(session, project)
    ctx = ctx_for(session, project, "reviewer", submission_id=sub.id, checklist_id=checklist.id)
    out = await get_tool("get_checklist").handler(ctx, {})
    assert all("ml_prior" not in i for i in out.output["items"])
    assert "still loading" in out.output["ml_prior_note"]


def test_insights_answer_503_with_retry_after_while_loading(client, project, student, loading):
    response = client.get(f"/api/projects/{project.id}/insights", headers=student.headers)
    assert response.status_code == 503
    assert "still loading" in response.json()["detail"] and response.headers["Retry-After"] == "5"


async def test_agent_save_skips_the_rescore_while_loading(session, project, loading):
    from app.ml.service import rescore_off_loop, scores_stale
    from app.models import DatasetCandidate

    session.add(DatasetCandidate(project_id=project.id, source="web", name="IMDB", url="https://x.test/i"))
    session.commit()
    assert await rescore_off_loop(session, project.id, {}) is False
    assert scores_stale(session, project)  # a later dataset list schedules the refresh


def test_upload_is_indexed_in_the_background(client, project, student):
    response = client.post(
        f"/api/projects/{project.id}/submissions",
        data={"kind": "text", "title": "Report", "text": TEXT},
        headers=student.headers,
    )
    assert response.status_code == 201
    assert response.json()["index_status"] == "indexing"  # the response is sent before the task runs
    sid = response.json()["id"]
    listed = client.get(f"/api/projects/{project.id}/submissions", headers=student.headers).json()
    assert [s["index_status"] for s in listed if s["id"] == sid] == ["indexed"]
    with Session(engine) as db:
        rows = db.exec(select(Embedding).where(Embedding.owner_type == "submission")).all()
    assert rows and all(r.owner_id == sid for r in rows)


def test_upload_while_loading_stays_unindexed_and_reports_failed(client, project, student, loading):
    response = client.post(
        f"/api/projects/{project.id}/submissions",
        data={"kind": "text", "title": "Report", "text": TEXT},
        headers=student.headers,
    )
    sid = response.json()["id"]
    detail = client.get(f"/api/projects/{project.id}/submissions/{sid}", headers=student.headers).json()
    assert detail["index_status"] == "failed"  # the task gave up waiting (0 s here); the review indexes it
    assert _embeddings() == 0


def test_link_submission_has_nothing_to_index(client, project, student):
    response = client.post(
        f"/api/projects/{project.id}/submissions",
        data={"kind": "github", "url": "https://github.com/octo/repo"},
        headers=student.headers,
    )
    assert response.json()["index_status"] == "none"


def test_memory_friendly_onnx_defaults():
    settings = get_settings()
    assert settings.ml_embed_threads == 1 and settings.ml_embed_batch_size <= 8
