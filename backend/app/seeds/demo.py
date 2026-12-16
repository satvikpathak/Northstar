"""A realistic demo workspace so the UI looks alive before any LLM call.

Dates are relative to the day the seed runs: the project started six weeks ago and is due in twelve weeks,
so the timeline, progress and "next milestone" always look current in a demo.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlmodel import Session, select

from app.auth import hash_password
from app.models import (
    Checklist,
    DatasetCandidate,
    Health,
    Milestone,
    Nudge,
    Paper,
    Project,
    ProjectStatus,
    Review,
    Role,
    ScopeVersion,
    Submission,
    User,
)

DEMO_PASSWORD = "demo1234"
DEMO_USERS = [
    ("student@demo.edu", "Priya Sharma", Role.student),
    ("faculty@demo.edu", "Dr. Anil Mehta", Role.faculty),
    ("admin@demo.edu", "Admin", Role.admin),
]

SCOPE = {
    "problem_statement": (
        "Smallholder farmers often notice crop leaf diseases only after they have spread, when treatment is "
        "costly or too late. This project builds a classifier that identifies common tomato, potato and "
        "pepper leaf diseases from a smartphone photo, so a farmer can get an early, offline diagnosis. "
        "Success means a macro-F1 of at least 0.90 on lab images and at least 0.70 on real field photos."
    ),
    "objectives": [
        "Curate a training set from PlantVillage with a leakage-free train/validation/test split",
        "Train a transfer-learning CNN baseline (MobileNetV3) and report macro-F1 per class",
        "Measure and improve robustness on field photos from PlantDoc",
        "Ship an offline Android demo that runs the quantised model in under 300 ms",
    ],
    "in_scope": [
        "15 disease and healthy classes for tomato, potato and pepper",
        "Image classification of a single leaf per photo",
        "On-device inference with TensorFlow Lite",
    ],
    "out_of_scope": [
        "Disease localisation or segmentation",
        "Drone or satellite imagery",
        "Treatment recommendations",
    ],
    "deliverables": [
        "Trained and quantised model with a model card",
        "Android demo app",
        "Reproducible training repository with README and tests",
        "Final report and viva presentation",
    ],
    "success_metrics": [
        "Macro-F1 >= 0.90 on the PlantVillage test split",
        "Macro-F1 >= 0.70 on PlantDoc field images",
        "Median on-device inference time < 300 ms",
    ],
    "risks": [
        {
            "risk": "Lab images with plain backgrounds do not generalise to field photos",
            "likelihood": "high",
            "impact": "high",
            "mitigation": "Test on PlantDoc early; add background augmentation and fine-tune on field images",
        },
        {
            "risk": "Near-duplicate images leak between train and test splits",
            "likelihood": "medium",
            "impact": "high",
            "mitigation": "Split by leaf/plant id where available and run perceptual-hash de-duplication",
        },
        {
            "risk": "Mobile app work takes longer than planned",
            "likelihood": "medium",
            "impact": "medium",
            "mitigation": "Start from the TensorFlow Lite image-classification sample app",
        },
    ],
    "feasibility_score": 78,
    "feasibility_notes": (
        "Feasible for a team of three in one semester: public labelled data exists and transfer learning "
        "keeps training cheap. The main uncertainty is field-photo robustness, which is planned as its own "
        "milestone with slack before the report."
    ),
}

# key, title, (start_week, end_week), effort, status, depends_on, critical, slack, checklist ids, deliverables
MILESTONES = [
    (
        "M1",
        "Literature review and problem definition",
        (0, 2),
        24,
        "done",
        [],
        True,
        0,
        ["cap-problem-statement", "cap-literature-review"],
        ["Related-work table", "Problem statement"],
    ),
    (
        "M2",
        "Dataset acquisition and preprocessing",
        (2, 4),
        30,
        "done",
        ["M1"],
        True,
        0,
        ["cap-dataset-ethics"],
        ["Cleaned dataset", "Split script with fixed seed"],
    ),
    (
        "M3",
        "Baseline CNN with transfer learning",
        (4, 7),
        36,
        "in_progress",
        ["M2"],
        True,
        0,
        ["cap-baseline", "cap-experiments-metrics"],
        ["Baseline notebook", "Per-class F1 table"],
    ),
    (
        "M4",
        "Field-image robustness experiments",
        (7, 12),
        40,
        "todo",
        ["M3"],
        True,
        0,
        ["cap-experiments-metrics", "cap-results-analysis"],
        ["Augmentation ablation", "PlantDoc evaluation"],
    ),
    (
        "M5",
        "Offline Android demo app",
        (8, 11),
        30,
        "todo",
        ["M3"],
        False,
        7,
        ["cap-demo"],
        ["APK", "Latency benchmark"],
    ),
    (
        "M6",
        "Final report and viva preparation",
        (12, 18),
        28,
        "todo",
        ["M4", "M5"],
        True,
        0,
        ["cap-report-structure", "cap-citations", "cap-limitations"],
        ["Final report", "Slides", "Demo video"],
    ),
]

MILESTONE_NOTES = {
    "M1": "Survey prior work on image-based plant disease detection and write the problem statement.",
    "M2": "Download PlantVillage and PlantDoc, pick the 15 classes, de-duplicate and fix the splits.",
    "M3": "Fine-tune MobileNetV3 on PlantVillage and report per-class F1 on the test split.",
    "M4": "Measure the drop on PlantDoc field photos and try augmentation and field fine-tuning.",
    "M5": "Build an offline Android app that runs the quantised model on a photo.",
    "M6": "Write the final report, record the demo video and prepare the viva slides.",
}

DATASETS = [
    {
        "source": "web",
        "name": "PlantVillage Dataset",
        "url": "https://github.com/spMohanty/PlantVillage-Dataset",
        "license": "unknown (check the repository before redistribution)",
        "size": "about 54,000 images, 38 classes",
        "modality": "image",
        "description": "Lab photos of single healthy and diseased leaves on plain backgrounds, 14 crops.",
        "fit_score": 92,
        "rationale": "Covers every target class with many images per class; the standard benchmark.",
        "status": "shortlisted",
    },
    {
        "source": "web",
        "name": "PlantDoc",
        "url": "https://github.com/pratikkayal/PlantDoc-Dataset",
        "license": "CC BY 4.0",
        "size": "about 2,600 images, 27 classes",
        "modality": "image",
        "description": "Real-world field photos of plant leaves with cluttered backgrounds.",
        "fit_score": 84,
        "rationale": "Field photos make it the right test set for robustness beyond lab conditions.",
        "status": "shortlisted",
    },
    {
        "source": "kaggle",
        "name": "Cassava Leaf Disease Classification",
        "url": "https://www.kaggle.com/competitions/cassava-leaf-disease-classification",
        "license": "Kaggle competition rules",
        "size": "about 21,000 images, 5 classes",
        "modality": "image",
        "description": "Smartphone photos of cassava leaves collected by farmers in Uganda.",
        "fit_score": 55,
        "rationale": "Realistic phone photos, but a different crop; useful only for extra pre-training.",
        "status": "suggested",
    },
]

PAPERS = [
    {
        "title": "Using Deep Learning for Image-Based Plant Disease Detection",
        "url": "https://doi.org/10.3389/fpls.2016.01419",
        "year": 2016,
        "venue": "Frontiers in Plant Science",
        "authors": "Sharada P. Mohanty, David P. Hughes, Marcel Salathe",
        "summary": "Trains AlexNet and GoogLeNet on PlantVillage; very high accuracy on held-out lab "
        "images, with a large drop on images from other sources.",
        "relevance": "The baseline this project reproduces; its accuracy drop off-distribution motivates M4.",
    },
    {
        "title": "PlantDoc: A Dataset for Visual Plant Disease Detection",
        "url": "https://arxiv.org/abs/1911.10317",
        "year": 2020,
        "venue": "CoDS-COMAD 2020",
        "authors": "Davinder Singh, Naman Jain, Pranjali Jain, Pratik Kayal, Sudhakar Kumawat, Nipun Batra",
        "summary": "Introduces field images for plant disease classification and detection; models "
        "trained only on lab images perform poorly on them.",
        "relevance": "Source of the field-photo test set and evidence for the domain-shift risk.",
    },
]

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

# item id, status, score, evidence, feedback
REVIEW_ITEMS = [
    (
        "cap-problem-statement",
        "met",
        1.0,
        '"We classify 15 tomato, potato and pepper leaf conditions ... Target: macro-F1 >= 0.90"',
        "Clear, measurable and tied to users.",
    ),
    (
        "cap-literature-review",
        "partial",
        0.6,
        '"We reviewed 7 papers ... A comparison table is in docs/related-work.md."',
        "Good coverage, but the report should summarise how your approach differs from the closest work.",
    ),
    (
        "cap-dataset-ethics",
        "partial",
        0.5,
        '"PlantVillage (15 classes, 20,639 images) split 70/15/15 with seed 42"',
        "Datasets are named but licences are not stated. Confirm the PlantVillage licence before reuse.",
    ),
    (
        "cap-methodology",
        "met",
        0.9,
        '"MobileNetV3-Small, ImageNet weights, fine-tuned for 10 epochs"',
        "Method is clear. Add the augmentation plan for field images.",
    ),
    (
        "cap-plan",
        "met",
        1.0,
        "Plan with 6 milestones and a critical path is in ProjectPilot.",
        "Realistic; keep the slack on the app milestone.",
    ),
    (
        "cap-baseline",
        "met",
        1.0,
        '"macro-F1 0.94 on the PlantVillage test split"',
        "Solid baseline with the right metric.",
    ),
    (
        "cap-experiments-metrics",
        "partial",
        0.5,
        '"We have not yet checked PlantVillage for near-duplicate images."',
        "Possible train/test leakage: run de-duplication before trusting 0.94. Report variance over 3 seeds.",
    ),
    (
        "cap-version-control",
        "missing",
        0.0,
        "No repository link was submitted.",
        "Add the GitHub URL to the project so commits can be checked.",
    ),
]


def _weighted_score(checklist: Checklist) -> float:
    weights = {item["id"]: float(item.get("weight", 1)) for item in checklist.items}
    total = sum(weights.get(i[0], 1.0) for i in REVIEW_ITEMS)
    got = sum(weights.get(i[0], 1.0) * i[2] for i in REVIEW_ITEMS)
    return round(100 * got / total, 1) if total else 0.0


def _add_review(session: Session, pid: int, submission_id: int, checklist: Checklist, now: datetime) -> None:
    titles = {item["id"]: item["title"] for item in checklist.items}
    session.add(
        Review(
            project_id=pid,
            submission_id=submission_id,
            checklist_id=checklist.id,
            items=[
                {
                    "item_id": item_id,
                    "title": titles.get(item_id, item_id),
                    "status": status,
                    "score": score,
                    "evidence": evidence,
                    "feedback": feedback,
                }
                for item_id, status, score, evidence, feedback in REVIEW_ITEMS
            ],
            overall_score=_weighted_score(checklist),
            verdict="Needs work",
            summary=(
                "A strong baseline and a clear problem statement. The main concern is evaluation: possible "
                "near-duplicate leakage in PlantVillage and a large drop on field photos (0.94 to 0.41)."
            ),
            strengths=[
                "Measurable success criteria",
                "Working transfer-learning baseline with per-class F1",
                "Field-photo test set chosen early",
            ],
            next_actions=[
                "De-duplicate PlantVillage and re-run the baseline",
                "State the licence of every dataset in the report",
                "Add the GitHub repository to the project",
            ],
            schedule_status=Health.at_risk,
            status="done",
            created_at=now - timedelta(days=2, hours=-1),
        )
    )


def seed_demo(session: Session, today: date | None = None) -> bool:
    """Create the demo users and project when the database has no users. Returns True if it seeded."""
    if session.exec(select(User.id).limit(1)).first() is not None:
        return False
    today = today or date.today()
    now = datetime.now(UTC)

    users = {}
    for email, name, role in DEMO_USERS:
        users[role] = User(email=email, name=name, role=role, password_hash=hash_password(DEMO_PASSWORD))
        session.add(users[role])
    checklist = session.exec(select(Checklist).where(Checklist.slug == "capstone-default")).first()
    session.flush()

    start = today - timedelta(weeks=6, days=today.weekday())  # a Monday, so due dates fall on Fridays
    project = Project(
        owner_id=users[Role.student].id,
        title="Crop Disease Detection from Leaf Images",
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
        status=ProjectStatus.in_progress,
        health=Health.at_risk,
        last_checkin_at=now - timedelta(days=1),
    )
    session.add(project)
    session.flush()
    pid = project.id

    session.add(ScopeVersion(project_id=pid, version=1, accepted=True, created_by="agent", **SCOPE))
    milestones = {}
    for key, title, (w0, w1), effort, status, deps, critical, slack, item_ids, deliverables in MILESTONES:
        due = start + timedelta(weeks=w1, days=-3)  # due on the Friday of the last week
        milestones[key] = Milestone(
            project_id=pid,
            key=key,
            title=title,
            description=MILESTONE_NOTES[key],
            deliverables=deliverables,
            depends_on=deps,
            effort_hours=effort,
            start_date=start + timedelta(weeks=w0),
            due_date=due,
            on_critical_path=critical,
            slack_days=slack,
            checklist_item_ids=item_ids,
            status=status,
            completed_at=datetime.combine(due, datetime.min.time(), tzinfo=UTC) if status == "done" else None,
        )
        session.add(milestones[key])
    session.add_all(DatasetCandidate(project_id=pid, **d) for d in DATASETS)
    session.add_all(Paper(project_id=pid, **p) for p in PAPERS)
    session.flush()

    submission = Submission(
        project_id=pid,
        milestone_id=milestones["M3"].id,
        stage="midterm",
        kind="text",
        title="Midterm progress report",
        text=SUBMISSION_TEXT,
        created_by=users[Role.student].id,
        created_at=now - timedelta(days=2),
    )
    session.add(submission)
    session.flush()
    if checklist is not None:  # seed_checklists runs first; without it there is no rubric to review against
        _add_review(session, pid, submission.id, checklist, now)
    session.add(
        Nudge(
            project_id=pid,
            kind="checkin",
            health=Health.at_risk,
            title="Baseline milestone is at risk",
            body=(
                "M3 (Baseline CNN) is due in a few days and is on the critical path, so any delay moves the "
                "final deadline. The review found possible train/test leakage: finish the de-duplication "
                "check and close M3 this week. M5 (Android app) has 7 days of slack if work must shift."
            ),
            data={"milestone": "M3", "on_critical_path": True},
            created_at=now - timedelta(days=1),
        )
    )
    session.commit()
    from app.ml.service import safe_rescore  # local import: the demo seed should not load ML eagerly

    safe_rescore(session, project, {})  # fit_score and its breakdown come from the hybrid reranker
    return True
