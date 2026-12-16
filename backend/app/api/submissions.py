"""Submissions (PDF, GitHub repo, pasted text or a link) and the reviews the Progress Reviewer wrote.

Called by: the frontend submit form (components/reviews/submit-form.tsx) through app.main.
Calls: app.services.pdf (PDF text), app.ml.refresh (evidence index), app.config, app.models.
"""

import re
import uuid
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile, status
from sqlmodel import col, select

from app.api.deps import CurrentUser, ProjectDep, SessionDep, get_child_or_404
from app.auth import get_project_for_user
from app.config import get_settings
from app.ml.refresh import index_statuses, index_submission_ml, schedule_index
from app.models import Milestone, Review, Submission
from app.schemas import ReviewOut, SubmissionDetail, SubmissionOut, normalize_github_repo_url
from app.services.pdf import PdfExtractionError, extract_pdf_text

router = APIRouter(prefix="/api", tags=["submissions"])

# Browsers sometimes send PDFs as octet-stream; the %PDF- header check below still applies.
PDF_CONTENT_TYPES = {"application/pdf", "application/x-pdf", "application/octet-stream"}
PREVIEW_CHARS = 500
CHUNK = 1024 * 1024


def _422(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def submission_out(sub: Submission, full: bool = False, index_status: str | None = None) -> SubmissionOut:
    data = {
        "id": sub.id,
        "project_id": sub.project_id,
        "milestone_id": sub.milestone_id,
        "stage": sub.stage,
        "kind": sub.kind,
        "title": sub.title,
        "url": sub.url,
        "has_file": bool(sub.file_path),
        "text_chars": len(sub.text or ""),
        "text_preview": (sub.text or "")[:PREVIEW_CHARS],
        "created_by": sub.created_by,
        "created_at": sub.created_at,
        "index_status": index_status or "none",
    }
    return SubmissionDetail(**data, text=sub.text or "") if full else SubmissionOut(**data)


def _save_pdf(upload: UploadFile, project_id: int) -> Path:
    """Stream the upload to disk, enforcing type and size; returns the stored path."""
    content_type = (upload.content_type or "").split(";")[0].strip().lower()
    if content_type not in PDF_CONTENT_TYPES:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Only PDF files are accepted for kind=pdf"
        )
    limit = get_settings().max_upload_mb * 1024 * 1024
    directory = Path(get_settings().upload_dir) / str(project_id)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{uuid.uuid4().hex}.pdf"
    size = 0
    try:
        with path.open("wb") as out:
            first = True
            while chunk := upload.file.read(CHUNK):
                if first and not chunk.startswith(b"%PDF-"):
                    raise HTTPException(
                        status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "The file is not a PDF (missing %PDF header)"
                    )
                first = False
                size += len(chunk)
                if size > limit:
                    raise HTTPException(
                        status.HTTP_413_CONTENT_TOO_LARGE,
                        f"File is larger than {get_settings().max_upload_mb} MB",
                    )
                out.write(chunk)
        if size == 0:
            raise _422("The uploaded file is empty")
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


def _http_url(value: str) -> str:
    value = value.strip()
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or len(value) > 2000:
        raise _422("url must be an http(s) link")
    return value


def _title_from_filename(name: str | None) -> str:
    stem = Path(name or "").stem
    return re.sub(r"\s+", " ", stem).strip()[:200] or "PDF submission"


@router.post(
    "/projects/{project_id}/submissions",
    response_model=SubmissionDetail,
    status_code=status.HTTP_201_CREATED,
)
def create_submission(
    project: ProjectDep,
    session: SessionDep,
    user: CurrentUser,
    background: BackgroundTasks,
    kind: Literal["pdf", "github", "text", "url"] = Form(...),
    title: str = Form(default="", max_length=200),
    stage: Literal["proposal", "midterm", "final", "any"] = Form(default="any"),
    milestone_id: int | None = Form(default=None),
    url: str | None = Form(default=None),
    text: str | None = Form(default=None),
    file: UploadFile | None = File(default=None),
) -> SubmissionOut:
    if milestone_id is not None:
        milestone = session.get(Milestone, milestone_id)
        if milestone is None or milestone.project_id != project.id:
            raise _422("milestone_id does not belong to this project")
    if kind != "pdf" and file is not None:
        raise _422("A file can only be uploaded with kind=pdf")

    sub = Submission(
        project_id=project.id,
        kind=kind,
        title=title.strip(),
        stage=stage,
        milestone_id=milestone_id,
        created_by=user.id,
    )
    if kind == "pdf":
        if file is None:
            raise _422("kind=pdf needs a file")
        path = _save_pdf(file, project.id)
        try:
            sub.text = extract_pdf_text(path)
        except PdfExtractionError as exc:
            path.unlink(missing_ok=True)
            raise _422(str(exc)) from None
        except Exception:
            path.unlink(missing_ok=True)
            raise
        if get_settings().keep_upload_files:
            sub.file_path = str(path)
        else:  # the host's disk is lost on restart: keep only the extracted text (in the database)
            path.unlink(missing_ok=True)
        sub.title = sub.title or _title_from_filename(file.filename)
    elif kind == "github":
        try:
            sub.url = normalize_github_repo_url(url or "")
        except ValueError as exc:
            raise _422(str(exc)) from None
        sub.title = sub.title or sub.url.removeprefix("https://github.com/")
    elif kind == "text":
        if not text or not text.strip():
            raise _422("kind=text needs non-empty text")
        max_text = get_settings().max_text_chars
        if len(text) > max_text:
            raise _422(f"text is longer than {max_text} characters")
        sub.text = text.strip()
        sub.title = sub.title or "Text submission"
    else:  # url
        sub.url = _http_url(url or "")
        sub.title = sub.title or sub.url[:200]

    session.add(sub)
    try:
        session.commit()
    except Exception:
        if sub.file_path:  # do not leave an orphaned upload behind
            Path(sub.file_path).unlink(missing_ok=True)
        raise
    session.refresh(sub)
    if (sub.text or "").strip():
        # Embed the chunks after the response: the upload returns at once and the submission shows
        # "indexing" until done; a review that starts first indexes it itself (find_evidence).
        schedule_index(sub.id)
        background.add_task(index_submission_ml, sub.id)
    return submission_out(sub, full=True, index_status=index_statuses(session, [sub])[sub.id])


@router.get("/projects/{project_id}/submissions", response_model=list[SubmissionOut])
def list_submissions(project: ProjectDep, session: SessionDep) -> list[SubmissionOut]:
    rows = session.exec(
        select(Submission)
        .where(Submission.project_id == project.id)
        .order_by(col(Submission.created_at).desc(), col(Submission.id).desc())
    )
    rows = list(rows)
    statuses = index_statuses(session, rows)
    return [submission_out(s, index_status=statuses[s.id]) for s in rows]


@router.get("/projects/{project_id}/submissions/{submission_id}", response_model=SubmissionDetail)
def get_submission(project: ProjectDep, submission_id: int, session: SessionDep) -> SubmissionOut:
    sub = get_child_or_404(session, Submission, submission_id, project.id, "Submission")
    return submission_out(sub, True, index_statuses(session, [sub])[sub.id])


@router.get("/projects/{project_id}/reviews", response_model=list[ReviewOut])
def list_reviews(project: ProjectDep, session: SessionDep, submission_id: int | None = None) -> list[Review]:
    query = select(Review).where(Review.project_id == project.id)
    if submission_id is not None:
        query = query.where(Review.submission_id == submission_id)
    return list(session.exec(query.order_by(col(Review.created_at).desc(), col(Review.id).desc())))


@router.get("/reviews/{review_id}", response_model=ReviewOut)
def get_review(review_id: int, session: SessionDep, user: CurrentUser) -> Review:
    review = session.get(Review, review_id)
    if review is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Review not found")
    get_project_for_user(review.project_id, session, user)  # 404 when the user cannot see the project
    return review
