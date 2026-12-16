"""The demo workspace's inputs: what a team would type in, never what the agents or the ML would produce.

The seed creates the accounts, the team's project idea, its course and checklist, and one realistic
progress report. Every output (scope, datasets and papers, plan, review, check-in) comes from the real agents
and the ML layer: run ``python -m app.cli demo-run --max-usd 2.00`` once against a real ANTHROPIC_API_KEY.

Dates are relative to the day the seed runs: the project started six weeks ago and is due in twelve weeks.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlmodel import Session, select

from app.auth import hash_password
from app.models import Checklist, Project, Role, Submission, User

DEMO_PASSWORD = "demo1234"
DEMO_USERS = [
    ("student@demo.edu", "Priya Sharma", Role.student),
    ("faculty@demo.edu", "Dr. Anil Mehta", Role.faculty),
    ("admin@demo.edu", "Admin", Role.admin),
]
DEMO_STUDENT = DEMO_USERS[0][0]
DEMO_TITLE = "Crop Disease Detection from Leaf Images"
DEMO_CHECKLIST = "capstone-default"
DEMO_SUBMISSION_TITLE = "Midterm progress report"

SUBMISSION_TEXT = """Midterm progress report - Crop Disease Detection from Leaf Images

1. Problem statement
We classify 15 tomato, potato and pepper leaf conditions from smartphone photos to give farmers an early,
offline diagnosis. Target: macro-F1 >= 0.90 on lab images and >= 0.70 on field photos.

2. Related work
We reviewed 7 papers, including Mohanty et al. (2016) and the PlantDoc dataset paper (Singh et al., 2020).
A comparison table is in docs/related-work.md.

3. Data
PlantVillage (15 classes, 20,639 images) split 70/15/15 with seed 42, stratified by class. PlantDoc field
images are held out for testing only. We have not yet checked PlantVillage for near-duplicate images.

4. Baseline
MobileNetV3-Small, ImageNet weights, fine-tuned for 10 epochs: macro-F1 0.94 on the PlantVillage test split.
On 300 PlantDoc images macro-F1 drops to 0.41.

5. Next steps
Background augmentation, fine-tuning on a small field set, and starting the Android app.
"""


def seed_demo(session: Session, today: date | None = None) -> bool:
    """Create the demo users and project inputs when the database has no users. Returns True if it seeded."""
    if session.exec(select(User.id).limit(1)).first() is not None:
        return False
    today = today or date.today()
    now = datetime.now(UTC)

    users = {}
    for email, name, role in DEMO_USERS:
        users[role] = User(email=email, name=name, role=role, password_hash=hash_password(DEMO_PASSWORD))
        session.add(users[role])
    checklist = session.exec(select(Checklist).where(Checklist.slug == DEMO_CHECKLIST)).first()
    session.flush()

    start = today - timedelta(weeks=6, days=today.weekday())  # a Monday, so due dates fall on Fridays
    project = Project(
        owner_id=users[Role.student].id,
        title=DEMO_TITLE,
        idea=(
            "A phone app that tells farmers which disease a tomato, potato or pepper leaf has from a photo, "
            "trained on public plant disease datasets."
        ),
        course="CS4099 Final Year Project",
        domain="Computer vision / agriculture",
        team_size=3,
        weekly_hours=10,
        start_date=start,
        deadline=start + timedelta(weeks=18),
        checklist_id=checklist.id if checklist else None,
    )
    session.add(project)
    session.flush()
    session.add(
        Submission(
            project_id=project.id,
            stage="midterm",
            kind="text",
            title=DEMO_SUBMISSION_TITLE,
            text=SUBMISSION_TEXT,
            created_by=users[Role.student].id,
            created_at=now - timedelta(days=2),
        )
    )
    session.commit()
    return True
