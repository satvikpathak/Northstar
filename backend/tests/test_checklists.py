from pathlib import Path

from sqlmodel import select

from app.models import Checklist, Project, Review, Submission
from app.seeds.loader import load_checklist_files, seed_checklists


def _body(**overrides):
    return {
        "slug": "iot-project",
        "name": "IoT project",
        "description": "For hardware teams",
        "items": [
            {
                "id": "iot-1",
                "title": "Circuit diagram",
                "stage": "proposal",
                "weight": 2,
                "evidence": "Schematic",
            },
            {"id": "iot-2", "title": "Power budget", "stage": "midterm", "weight": 1},
        ],
    } | overrides


def test_seed_files_are_valid_and_cover_required_checklists():
    specs = {spec.slug: spec for spec in load_checklist_files()}
    assert {"capstone-default", "ml-project", "agentic-ai", "ai-ml-essentials", "hackathon"} <= specs.keys()
    assert len(specs["capstone-default"].items) >= 14
    assert specs["capstone-default"].is_default
    assert {item.stage for item in specs["capstone-default"].items} >= {"proposal", "midterm", "final"}


def test_ai_ml_essentials_checklist_holds_exactly_four_items():
    spec = {s.slug: s for s in load_checklist_files()}["ai-ml-essentials"]
    assert [i.id for i in spec.items] == [
        "ess-ml-capability",
        "ess-model-choice",
        "ess-dependencies",
        "ess-mvp-scope",
    ]
    assert not spec.is_default and all(i.description and i.evidence for i in spec.items)
    assert "thin interface" in spec.items[0].description


def test_seeding_is_idempotent_and_keeps_customised_rows(session):
    assert seed_checklists(session) == 5
    assert seed_checklists(session) == 0
    row = session.exec(select(Checklist).where(Checklist.slug == "ml-project")).one()
    row.name = "Edited live"
    row.customized = True
    session.add(row)
    session.commit()
    assert seed_checklists(session) == 0
    session.refresh(row)
    assert row.name == "Edited live"


def test_seeding_restores_an_uncustomised_row(session):
    seed_checklists(session)
    row = session.exec(select(Checklist).where(Checklist.slug == "ml-project")).one()
    row.items = []
    session.add(row)
    session.commit()
    assert seed_checklists(session) == 1
    session.refresh(row)
    assert len(row.items) >= 7


def test_custom_seed_directory(session, tmp_path: Path):
    (tmp_path / "x.yaml").write_text("slug: tiny\nname: Tiny\nitems:\n  - {id: a, title: A}\n")
    assert seed_checklists(session, tmp_path) == 1


def test_list_and_get_checklists(client, student):
    res = client.get("/api/checklists", headers=student.headers)
    assert res.status_code == 200
    rows = res.json()
    assert rows[0]["slug"] == "capstone-default"  # default first
    assert {r["slug"] for r in rows} >= {"capstone-default", "ml-project", "agentic-ai", "hackathon"}
    one = client.get(f"/api/checklists/{rows[0]['id']}", headers=student.headers)
    assert one.status_code == 200
    item = one.json()["items"][0]
    assert set(item) == {"id", "title", "description", "stage", "weight", "evidence"}
    assert client.get("/api/checklists/9999", headers=student.headers).status_code == 404
    assert client.get("/api/checklists").status_code == 401


def test_students_cannot_write_checklists(client, student):
    assert client.post("/api/checklists", json=_body(), headers=student.headers).status_code == 403
    assert client.put("/api/checklists/1", json=_body(), headers=student.headers).status_code == 403
    assert client.delete("/api/checklists/1", headers=student.headers).status_code == 403


def test_faculty_creates_and_updates_checklist(client, faculty):
    res = client.post("/api/checklists", json=_body(), headers=faculty.headers)
    assert res.status_code == 201
    created = res.json()
    assert created["customized"] is True
    assert created["items"][1]["stage"] == "midterm"
    assert created["updated_at"].endswith(("Z", "+00:00"))

    dup = client.post("/api/checklists", json=_body(), headers=faculty.headers)
    assert dup.status_code == 409

    res = client.put(
        f"/api/checklists/{created['id']}",
        json=_body(name="IoT v2", is_default=True),
        headers=faculty.headers,
    )
    assert res.status_code == 200
    assert res.json()["name"] == "IoT v2"
    defaults = [c for c in client.get("/api/checklists", headers=faculty.headers).json() if c["is_default"]]
    assert [c["slug"] for c in defaults] == ["iot-project"]

    clash = client.put(
        f"/api/checklists/{created['id']}", json=_body(slug="ml-project"), headers=faculty.headers
    )
    assert clash.status_code == 409


def test_checklist_validation(client, faculty):
    bad_stage = _body(items=[{"id": "a", "title": "A", "stage": "week-3"}])
    assert client.post("/api/checklists", json=bad_stage, headers=faculty.headers).status_code == 422
    dup_ids = _body(items=[{"id": "a", "title": "A"}, {"id": "a", "title": "B"}])
    assert client.post("/api/checklists", json=dup_ids, headers=faculty.headers).status_code == 422
    no_items = _body(items=[])
    assert client.post("/api/checklists", json=no_items, headers=faculty.headers).status_code == 422
    bad_weight = _body(items=[{"id": "a", "title": "A", "weight": 0}])
    assert client.post("/api/checklists", json=bad_weight, headers=faculty.headers).status_code == 422
    bad_slug = _body(slug="Has Spaces")
    assert client.post("/api/checklists", json=bad_slug, headers=faculty.headers).status_code == 422


def test_only_admin_deletes_and_in_use_checklists_are_kept(client, faculty, admin, session, project):
    rows = client.get("/api/checklists", headers=admin.headers).json()
    ml = next(r for r in rows if r["slug"] == "ml-project")
    capstone = next(r for r in rows if r["slug"] == "capstone-default")
    assert client.delete(f"/api/checklists/{ml['id']}", headers=faculty.headers).status_code == 403

    db_project = session.get(Project, project.id)
    db_project.checklist_id = ml["id"]
    session.add(db_project)
    session.commit()
    assert client.delete(f"/api/checklists/{ml['id']}", headers=admin.headers).status_code == 204
    session.refresh(db_project)
    assert db_project.checklist_id is None
    assert client.get(f"/api/checklists/{ml['id']}", headers=admin.headers).status_code == 404

    sub = Submission(project_id=project.id, kind="text", text="hi")
    session.add(sub)
    session.commit()
    session.add(Review(project_id=project.id, submission_id=sub.id, checklist_id=capstone["id"]))
    session.commit()
    assert client.delete(f"/api/checklists/{capstone['id']}", headers=admin.headers).status_code == 409


def test_changed_default_survives_a_restart(client, faculty, session):
    res = client.post("/api/checklists", json=_body(is_default=True), headers=faculty.headers)
    assert res.status_code == 201
    seed_checklists(session)  # what the next start-up does
    defaults = session.exec(select(Checklist).where(Checklist.is_default)).all()
    assert [c.slug for c in defaults] == ["iot-project"]


def test_seeder_adds_missing_customized_column(session):
    from sqlalchemy import text

    session.exec(text("ALTER TABLE checklist DROP COLUMN customized"))
    session.commit()
    assert seed_checklists(session) == 5
    assert all(c.customized is False for c in session.exec(select(Checklist)))


def test_seeder_does_not_add_a_second_default(session, client, faculty):
    # A default chosen before checklists were flagged customized (an older database).
    ml = session.exec(select(Checklist).where(Checklist.slug == "ml-project")).one()
    capstone = session.exec(select(Checklist).where(Checklist.slug == "capstone-default")).one()
    ml.is_default, capstone.is_default = True, False
    session.add_all([ml, capstone])
    session.commit()
    seed_checklists(session)
    assert [c.slug for c in session.exec(select(Checklist).where(Checklist.is_default))] == ["ml-project"]


def test_legacy_course_checklist_is_renamed_with_its_reviews_and_milestones(session):
    """A database seeded before the rename keeps its row (and id) under the new slug and the new item ids."""
    from datetime import date

    from app.models import Milestone, User

    owner = User(email="legacy@example.com", name="Legacy", password_hash="x")
    session.add(owner)
    session.commit()
    legacy = Checklist(
        slug="nndl-lab-guidelines",
        name="Old name",
        items=[{"id": "nndl-ml-capability", "title": "ML", "stage": "any", "weight": 1}],
    )
    session.add(legacy)
    session.commit()
    project = Project(
        owner_id=owner.id,
        title="P",
        idea="i",
        checklist_id=legacy.id,
        start_date=date(2026, 1, 1),
        deadline=date(2026, 6, 1),
    )
    session.add(project)
    session.commit()
    submission = Submission(project_id=project.id, kind="text", title="s")
    session.add(submission)
    session.commit()
    review = Review(
        project_id=project.id,
        submission_id=submission.id,
        checklist_id=legacy.id,
        items=[{"item_id": "nndl-ml-capability", "status": "met"}],
    )
    milestone = Milestone(
        project_id=project.id,
        key="M1",
        title="m",
        start_date=date(2026, 1, 1),
        due_date=date(2026, 2, 1),
        checklist_item_ids=["nndl-mvp-scope", "cap-demo"],
    )
    other_project = Project(
        owner_id=owner.id, title="Q", idea="j", start_date=date(2026, 1, 1), deadline=date(2026, 6, 1)
    )
    session.add_all([review, milestone, other_project])
    session.commit()
    unrelated = Milestone(
        project_id=other_project.id,
        key="M1",
        title="m",
        start_date=date(2026, 1, 1),
        due_date=date(2026, 2, 1),
        checklist_item_ids=["nndl-own-item"],
    )
    session.add(unrelated)
    session.commit()

    seed_checklists(session)

    rows = session.exec(
        select(Checklist).where(Checklist.slug.in_(["nndl-lab-guidelines", "ai-ml-essentials"]))
    ).all()
    assert [(r.id, r.slug) for r in rows] == [(legacy.id, "ai-ml-essentials")]
    assert [i["id"] for i in rows[0].items][0] == "ess-ml-capability"
    session.refresh(review)
    session.refresh(milestone)
    assert review.items[0]["item_id"] == "ess-ml-capability"
    assert milestone.checklist_item_ids == ["ess-mvp-scope", "cap-demo"]
    session.refresh(unrelated)
    assert unrelated.checklist_item_ids == ["nndl-own-item"]  # another checklist's ids
    assert seed_checklists(session) == 0  # idempotent
