from datetime import date

import pytest
from fastapi import HTTPException
from sqlmodel import select

from app.models import Milestone, Project, ProjectStatus, Proposal, ScopeVersion, Submission
from app.schemas import PlanPayload
from app.services.proposals import apply_proposal

SCOPE_PAYLOAD = {
    "problem_statement": "Detect 38 leaf diseases from smartphone photos.",
    "objectives": ["Train a CNN", "Ship an Android demo"],
    "in_scope": ["PlantVillage classes"],
    "out_of_scope": ["Pest detection"],
    "deliverables": ["Model", "App", "Report"],
    "success_metrics": ["Macro-F1 >= 0.9"],
    "risks": [
        {"risk": "Domain shift", "likelihood": "medium", "impact": "high", "mitigation": "Field photos"}
    ],
    "feasibility_score": 78,
    "feasibility_notes": "Data is public.",
}


def _plan(**overrides):
    milestones = [
        {
            "key": "M1",
            "title": "Data pipeline",
            "description": "Download and split",
            "deliverables": ["Splits"],
            "depends_on": [],
            "effort_hours": 20,
            "start_date": "2026-01-05",
            "due_date": "2026-01-23",
            "on_critical_path": True,
            "slack_days": 0,
            "checklist_item_ids": ["cap-dataset-ethics"],
        },
        {
            "key": "M2",
            "title": "Baseline",
            "depends_on": ["M1"],
            "effort_hours": 30,
            "start_date": "2026-01-26",
            "due_date": "2026-02-20",
        },
        {
            "key": "M3",
            "title": "Report",
            "depends_on": ["M2"],
            "effort_hours": 10,
            "start_date": "2026-02-23",
            "due_date": "2026-03-06",
            "slack_days": 5,
        },
    ]
    return {
        "summary": "Three phases",
        "fits_deadline": True,
        "critical_path": ["M1", "M2"],
        "milestones": milestones,
    } | overrides


def _proposal(session, project, kind, payload, status="draft"):
    proposal = Proposal(
        project_id=project.id, kind=kind, title=f"{kind} proposal", payload=payload, status=status
    )
    session.add(proposal)
    session.commit()
    return proposal


def test_list_proposals_with_status_filter(client, session, student, project):
    _proposal(session, project, "scope", SCOPE_PAYLOAD)
    _proposal(session, project, "plan", _plan(), status="rejected")
    url = f"/api/projects/{project.id}/proposals"
    assert len(client.get(url, headers=student.headers).json()) == 2
    drafts = client.get(f"{url}?status=draft", headers=student.headers).json()
    assert [p["kind"] for p in drafts] == ["scope"]


def test_accept_scope_proposal(client, session, student, project):
    proposal = _proposal(session, project, "scope", SCOPE_PAYLOAD)
    res = client.post(f"/api/projects/{project.id}/proposals/{proposal.id}/accept", headers=student.headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["proposal"]["status"] == "accepted"
    assert body["proposal"]["decided_by"] == student.id
    assert body["scope"]["accepted"] is True
    assert body["scope"]["created_by"] == "agent"
    assert body["scope"]["feasibility_score"] == 78
    assert body["milestones"] is None
    session.expire_all()
    assert session.get(Project, project.id).status == ProjectStatus.scoped

    again = client.post(f"/api/projects/{project.id}/proposals/{proposal.id}/accept", headers=student.headers)
    assert again.status_code == 409


def test_accept_scope_with_edited_payload(client, session, student, project):
    proposal = _proposal(session, project, "scope", SCOPE_PAYLOAD)
    edited = SCOPE_PAYLOAD | {"problem_statement": "Edited by the team"}
    res = client.post(
        f"/api/projects/{project.id}/proposals/{proposal.id}/accept",
        json={"payload": edited},
        headers=student.headers,
    )
    assert res.status_code == 200
    assert res.json()["scope"]["problem_statement"] == "Edited by the team"
    assert res.json()["proposal"]["payload"]["problem_statement"] == "Edited by the team"


def test_accept_plan_proposal_replaces_milestones(client, session, student, project):
    old = Milestone(
        project_id=project.id,
        key="M1",
        title="Data pipeline",
        status="done",
        start_date=date(2026, 1, 1),
        due_date=date(2026, 1, 10),
    )
    gone = Milestone(
        project_id=project.id,
        key="M9",
        title="Dropped",
        start_date=date(2026, 1, 1),
        due_date=date(2026, 1, 10),
    )
    session.add_all([old, gone])
    session.commit()
    linked = Submission(project_id=project.id, kind="text", text="x", milestone_id=old.id)
    orphan = Submission(project_id=project.id, kind="text", text="y", milestone_id=gone.id)
    session.add_all([linked, orphan])
    session.commit()

    proposal = _proposal(session, project, "plan", _plan())
    res = client.post(f"/api/projects/{project.id}/proposals/{proposal.id}/accept", headers=student.headers)
    assert res.status_code == 200, res.text
    milestones = res.json()["milestones"]
    assert [m["key"] for m in milestones] == ["M1", "M2", "M3"]
    by_key = {m["key"]: m for m in milestones}
    assert by_key["M2"]["on_critical_path"] is True  # from critical_path
    assert by_key["M3"]["on_critical_path"] is False
    assert by_key["M1"]["status"] == "done"  # same key and title: progress kept
    assert by_key["M1"]["checklist_item_ids"] == ["cap-dataset-ethics"]

    session.expire_all()
    rows = session.exec(select(Milestone).where(Milestone.project_id == project.id)).all()
    assert sorted(m.key for m in rows) == ["M1", "M2", "M3"]
    assert session.get(Submission, linked.id).milestone_id == by_key["M1"]["id"]
    assert session.get(Submission, orphan.id).milestone_id is None
    assert session.get(Project, project.id).status == ProjectStatus.planned

    detail = client.get(f"/api/projects/{project.id}", headers=student.headers).json()
    assert detail["pending_proposals"] == []
    assert detail["progress_pct"] == 33  # 20 of 60 effort hours (M1 kept its done status)


@pytest.mark.parametrize(
    "payload, message",
    [
        (_plan(milestones=[]), "at least 1"),
        (_plan(critical_path=["M7"]), "critical_path"),
        (_plan(milestones=[_plan()["milestones"][0] | {"due_date": "2026-01-01"}]), "before start_date"),
        (_plan(milestones=[_plan()["milestones"][0], _plan()["milestones"][0]]), "Duplicate"),
        (_plan(milestones=[_plan()["milestones"][1]]), "unknown milestones"),
        ({"summary": "no milestones key"}, "Field required"),
        (_plan(milestones=[_plan()["milestones"][0] | {"title": "   "}]), "must not be blank"),
    ],
)
def test_invalid_plan_payload_returns_422_and_writes_nothing(
    client, session, student, project, payload, message
):
    proposal = _proposal(session, project, "plan", payload)
    res = client.post(f"/api/projects/{project.id}/proposals/{proposal.id}/accept", headers=student.headers)
    assert res.status_code == 422
    assert message in str(res.json()["detail"])
    session.expire_all()
    assert session.get(Proposal, proposal.id).status == "draft"
    assert session.exec(select(Milestone)).all() == []


def test_cyclic_plan_is_rejected():
    plan = _plan()
    plan["milestones"][0]["depends_on"] = ["M3"]
    with pytest.raises(ValueError, match="cycle"):
        PlanPayload.model_validate(plan)


def test_invalid_scope_override_returns_422(client, session, student, project):
    proposal = _proposal(session, project, "scope", SCOPE_PAYLOAD)
    res = client.post(
        f"/api/projects/{project.id}/proposals/{proposal.id}/accept",
        json={"payload": {"objectives": ["no statement"]}},
        headers=student.headers,
    )
    assert res.status_code == 422
    assert session.exec(select(ScopeVersion)).all() == []


def test_unknown_kind_is_422(client, session, student, project):
    proposal = _proposal(session, project, "budget", {"x": 1})
    res = client.post(f"/api/projects/{project.id}/proposals/{proposal.id}/accept", headers=student.headers)
    assert res.status_code == 422


def test_reject_proposal(client, session, student, project):
    proposal = _proposal(session, project, "plan", _plan())
    url = f"/api/projects/{project.id}/proposals/{proposal.id}"
    res = client.post(f"{url}/reject", headers=student.headers)
    assert res.status_code == 200
    assert res.json()["status"] == "rejected"
    assert client.post(f"{url}/reject", headers=student.headers).status_code == 409
    assert client.post(f"{url}/accept", headers=student.headers).status_code == 409


def test_proposal_access_control(client, session, student, other_student, project, make_project):
    proposal = _proposal(session, project, "scope", SCOPE_PAYLOAD)
    url = f"/api/projects/{project.id}/proposals"
    assert client.get(url, headers=other_student.headers).status_code == 404
    assert client.post(f"{url}/{proposal.id}/accept", headers=other_student.headers).status_code == 404

    other = make_project(other_student, "Other")
    foreign = _proposal(session, other, "scope", SCOPE_PAYLOAD)
    assert client.post(f"{url}/{foreign.id}/accept", headers=student.headers).status_code == 404


def test_apply_proposal_service_directly(session, student, project):
    proposal = _proposal(session, project, "plan", _plan())
    result = apply_proposal(session, proposal, student.user)
    assert [m.key for m in result["milestones"]] == ["M1", "M2", "M3"]
    with pytest.raises(HTTPException) as exc:
        apply_proposal(session, proposal, student.user)
    assert exc.value.status_code == 409


def test_plan_payload_tolerates_agent_number_formats():
    plan = _plan()
    plan["milestones"][0]["effort_hours"] = 12.6
    plan["milestones"][0]["slack_days"] = 2.0
    plan["milestones"][0]["extra_field_from_agent"] = "ignored"
    parsed = PlanPayload.model_validate(plan)
    assert (parsed.milestones[0].effort_hours, parsed.milestones[0].slack_days) == (13, 2)


def test_a_proposal_decided_elsewhere_cannot_be_applied_again(session, student, project):
    """Simulates the losing side of a race: the row was decided after this request loaded it."""
    from sqlmodel import Session

    from app.db import engine

    proposal = _proposal(session, project, "plan", _plan())
    with Session(engine) as other:
        row = other.get(Proposal, proposal.id)
        row.status = "rejected"
        other.add(row)
        other.commit()
    assert proposal.status == "draft"  # stale copy, as a concurrent request would hold
    with pytest.raises(HTTPException) as exc:
        apply_proposal(session, proposal, student.user)
    assert exc.value.status_code == 409
    assert session.exec(select(Milestone)).all() == []
