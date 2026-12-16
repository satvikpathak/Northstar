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


@pytest.fixture(autouse=True)
def _fresh_index_state():
    """Task state is per process and test databases reuse ids: start each test clean."""
    from app.ml import refresh

    getattr(refresh, "_index_pending", set()).clear()
    refresh._index_failures.clear()
    yield
    getattr(refresh, "_index_pending", set()).clear()
    refresh._index_failures.clear()


@pytest.fixture
def loading(monkeypatch):
    """The warm-up has started but the model is not loaded yet; requests do not wait."""
    warmup.reset_warmup()
    monkeypatch.setattr(warmup, "_started", True)
    monkeypatch.setattr(get_settings(), "ml_model_wait_seconds", 0.0)
    monkeypatch.setattr(get_settings(), "ml_background_wait_seconds", 0.0)
    yield
    warmup.reset_warmup()


def _status_eventually(client, project, student, sid, wanted, timeout=30.0) -> bool:
    """Indexing runs in a detached thread: poll the submission until it reaches ``wanted``."""
    import time

    deadline = time.time() + timeout
    while time.time() < deadline:
        url = f"/api/projects/{project.id}/submissions/{sid}"
        if client.get(url, headers=student.headers).json()["index_status"] == wanted:
            return True
        time.sleep(0.02)
    return False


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


async def test_agent_save_rescores_with_its_inputs_once_the_model_is_ready(
    session, project, loading, monkeypatch
):
    import time

    from app.ml.service import rescore_off_loop
    from app.models import DatasetCandidate

    monkeypatch.setattr(get_settings(), "ml_background_wait_seconds", 5.0)
    dataset = DatasetCandidate(project_id=project.id, source="web", name="IMDB", url="https://x.test/i")
    session.add(dataset)
    session.commit()
    inputs = {("dataset", dataset.id): {"downloads": 4321}}
    assert await rescore_off_loop(session, project.id, inputs) is False  # deferred while loading
    assert _scores() == []
    warmup._ready.set()  # the warm-up finishes
    deadline = time.time() + 5
    while not _scores() and time.time() < deadline:
        time.sleep(0.02)
    assert [s.inputs.get("downloads") for s in _scores()] == [4321]  # the save's inputs were kept


def _scores():
    from app.ml.models import MLScore

    with Session(engine) as db:
        return list(db.exec(select(MLScore)))


def test_upload_is_indexed_in_the_background(client, project, student):
    response = client.post(
        f"/api/projects/{project.id}/submissions",
        data={"kind": "text", "title": "Report", "text": TEXT},
        headers=student.headers,
    )
    assert response.status_code == 201
    assert response.json()["index_status"] == "indexing"  # the response is sent before the task runs
    sid = response.json()["id"]
    assert _status_eventually(client, project, student, sid, "indexed")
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
    # the task gave up waiting (0 s here); the review indexes it when it runs
    assert _status_eventually(client, project, student, sid, "failed")
    assert _embeddings() == 0


def test_text_without_a_task_is_not_indexed_rather_than_indexing(client, session, project, student):
    sub = _submission(session, project)  # e.g. uploaded before a restart: no task in this process
    detail = client.get(f"/api/projects/{project.id}/submissions/{sub.id}", headers=student.headers).json()
    assert detail["index_status"] == "not_indexed"


async def test_bm25_fallback_does_not_block_the_event_loop(session, project, loading, monkeypatch):
    import asyncio
    import time

    from app.agents.tools import evidence

    def slow_keyword_index(submission):
        time.sleep(0.3)  # a long submission
        return real(submission)

    real = evidence.keyword_index
    monkeypatch.setattr(evidence, "keyword_index", slow_keyword_index)
    sub = _submission(session, project)
    ticks = 0

    async def ticker():
        nonlocal ticks
        while True:
            await asyncio.sleep(0.01)
            ticks += 1

    task = asyncio.create_task(ticker())
    ctx = ctx_for(session, project, "reviewer", submission_id=sub.id)
    await get_tool("find_evidence").handler(ctx, {"query": "IMDB dataset"})
    task.cancel()
    assert ticks >= 10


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


def test_tasks_do_not_wait_for_the_model_in_the_request_task(loading, monkeypatch):
    """While loading, the BackgroundTasks entry returns at once and the waiting happens in its own thread
    (so the request's database connection is released)."""
    import time

    from app.ml import refresh

    monkeypatch.setattr(get_settings(), "ml_background_wait_seconds", 1.0)
    started = time.time()
    refresh.refresh_project_ml(12345)
    refresh.index_submission_ml(12345)
    assert time.time() - started < 0.2
