"""Export of your own data and account deletion (GDPR-style rights)."""

from sqlmodel import select

from app.models import AgentRun, ChatMessage, Project, ProjectMember, Submission, User
from tests.conftest import PASSWORD


def test_export_contains_only_my_data(client, student, other_student, make_project, session):
    mine = make_project(student, title="Mine")
    theirs = make_project(other_student, title="Theirs")
    session.add(ChatMessage(project_id=mine.id, role="user", content="my question"))
    session.add(ChatMessage(project_id=theirs.id, role="user", content="their secret"))
    session.commit()
    res = client.get("/api/account/export", headers=student.headers)
    assert res.status_code == 200
    assert "attachment" in res.headers["content-disposition"]
    assert res.headers["cache-control"] == "no-store"
    data = res.json()
    assert data["user"]["email"] == student.user.email
    assert "password_hash" not in res.text
    assert [p["project"]["title"] for p in data["projects"]] == ["Mine"]
    assert "my question" in res.text and "their secret" not in res.text and "Theirs" not in res.text


def test_export_needs_login(client):
    assert client.get("/api/account/export").status_code == 401


def test_delete_needs_the_password(client, student):
    res = client.request(
        "DELETE", "/api/account", json={"password": "wrong-password"}, headers=student.headers
    )
    assert res.status_code == 403


def test_delete_rejects_extra_keys(client, student):
    res = client.request(
        "DELETE", "/api/account", json={"password": PASSWORD, "user_id": 2}, headers=student.headers
    )
    assert res.status_code == 422


def test_delete_removes_me_and_my_projects_but_not_others(
    client, student, other_student, make_project, add_member, session
):
    mine = make_project(student, title="Mine")
    theirs = make_project(other_student, title="Theirs")
    add_member(theirs, student)
    session.add(AgentRun(project_id=theirs.id, agent="mentor", user_id=student.id))
    session.add(Submission(project_id=theirs.id, kind="text", text="t", created_by=student.id))
    session.add(ChatMessage(project_id=mine.id, role="user", content="bye"))
    session.commit()
    mine_id, theirs_id, sid = mine.id, theirs.id, student.id

    res = client.request("DELETE", "/api/account", json={"password": PASSWORD}, headers=student.headers)
    assert res.status_code == 204
    session.expire_all()
    assert session.get(User, sid) is None
    assert session.get(Project, mine_id) is None
    assert session.exec(select(ChatMessage).where(ChatMessage.project_id == mine_id)).all() == []
    assert session.get(Project, theirs_id) is not None
    assert session.exec(select(ProjectMember).where(ProjectMember.user_id == sid)).all() == []
    assert session.exec(select(AgentRun).where(AgentRun.user_id == sid)).all() == []
    assert session.exec(select(Submission).where(Submission.created_by == sid)).all() == []
    # The old token no longer works.
    assert client.get("/api/auth/me", headers=student.headers).status_code == 401


def test_last_admin_cannot_delete_themselves(client, admin):
    res = client.request("DELETE", "/api/account", json={"password": PASSWORD}, headers=admin.headers)
    assert res.status_code == 409


def test_export_includes_my_agent_runs_in_a_teammates_project(
    client, student, other_student, make_project, session
):
    """A run I started in someone else's project is mine (AgentRun.user_id); a teammate's run there is not."""
    from app.models import AgentStep

    theirs = make_project(other_student, title="Theirs")
    session.add(ProjectMember(project_id=theirs.id, user_id=student.id))
    mine = AgentRun(project_id=theirs.id, agent="mentor", user_id=student.id, task="my task", status="done")
    other = AgentRun(project_id=theirs.id, agent="mentor", user_id=other_student.id, task="their task")
    session.add_all([mine, other])
    session.commit()
    session.add_all([AgentStep(run_id=mine.id, idx=0, type="text", payload={"text": "my step"})])
    session.commit()
    data = client.get("/api/account/export", headers=student.headers).json()
    assert [r["task"] for r in data["agent_runs_elsewhere"]] == ["my task"]
    assert [s["run_id"] for s in data["agent_steps_elsewhere"]] == [mine.id]
    assert "their task" not in str(data)


def _ml_rows(session, project_id: int) -> None:
    from app.ml.models import Embedding, MLScore

    session.add(
        Embedding(
            owner_type="project",
            owner_id=project_id,
            project_id=project_id,
            text_hash="h",
            model="m",
            dim=1,
            vector=b"\x00\x00\x80?",
            text=f"chunk of {project_id}",
        )
    )
    session.add(MLScore(owner_type="dataset", owner_id=project_id, project_id=project_id, score=0.5))


def test_export_includes_my_ml_rows_and_spend_but_no_vectors(
    client, student, other_student, make_project, session
):
    from app.models import ModelCallLedger

    mine = make_project(student, title="Mine")
    theirs = make_project(other_student, title="Theirs")
    _ml_rows(session, mine.id)
    _ml_rows(session, theirs.id)
    session.add(ModelCallLedger(kind="run_start", user_id=student.id, project_id=mine.id))
    session.add(ModelCallLedger(kind="run_start", user_id=other_student.id, project_id=theirs.id))
    session.commit()
    data = client.get("/api/account/export", headers=student.headers).json()
    (project,) = data["projects"]
    assert [e["text"] for e in project["ml_embeddings"]] == [f"chunk of {mine.id}"]
    assert all("vector" not in e for e in project["ml_embeddings"])
    assert [s["project_id"] for s in project["ml_scores"]] == [mine.id]
    assert [r["project_id"] for r in data["spend_ledger"]] == [mine.id]
    assert f"chunk of {theirs.id}" not in str(data)


def test_delete_removes_my_ml_rows_and_unlinks_my_spend(
    client, student, other_student, make_project, session
):
    from app.ml.models import Embedding, MLScore
    from app.models import ModelCallLedger

    mine = make_project(student, title="Mine")
    theirs = make_project(other_student, title="Theirs")
    _ml_rows(session, mine.id)
    _ml_rows(session, theirs.id)
    session.add(ModelCallLedger(kind="call", user_id=student.id, project_id=mine.id, actual_usd=0.25))
    session.commit()
    mine_id, theirs_id, sid = mine.id, theirs.id, student.id

    res = client.request("DELETE", "/api/account", json={"password": PASSWORD}, headers=student.headers)
    assert res.status_code == 204
    session.expire_all()
    assert session.exec(select(Embedding).where(Embedding.project_id == mine_id)).all() == []
    assert session.exec(select(MLScore).where(MLScore.project_id == mine_id)).all() == []
    assert len(session.exec(select(Embedding).where(Embedding.project_id == theirs_id)).all()) == 1
    assert len(session.exec(select(MLScore).where(MLScore.project_id == theirs_id)).all()) == 1
    assert session.exec(select(ModelCallLedger).where(ModelCallLedger.user_id == sid)).all() == []
    (spend,) = session.exec(select(ModelCallLedger)).all()
    assert spend.user_id is None and spend.actual_usd == 0.25  # the spend still counts toward the caps


def test_export_includes_ml_chunks_of_my_submissions_in_a_teammates_project(
    client, student, other_student, make_project, session
):
    from app.ml.models import Embedding

    theirs = make_project(other_student, title="Theirs")
    session.add(ProjectMember(project_id=theirs.id, user_id=student.id))
    mine = Submission(project_id=theirs.id, kind="text", text="my report", created_by=student.id)
    other = Submission(project_id=theirs.id, kind="text", text="their report", created_by=other_student.id)
    session.add_all([mine, other])
    session.commit()
    for sub, text in ((mine, "my chunk"), (other, "their chunk")):
        session.add(
            Embedding(
                owner_type="submission",
                owner_id=sub.id,
                project_id=theirs.id,
                text_hash="h",
                model="m",
                dim=1,
                vector=b"\x00\x00\x80?",
                text=text,
            )
        )
    session.commit()
    data = client.get("/api/account/export", headers=student.headers).json()
    assert [e["text"] for e in data["ml_embeddings_elsewhere"]] == ["my chunk"]
    assert "their chunk" not in str(data)
