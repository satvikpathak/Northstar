"""Request and response models for the REST API.

Responses are built from the table models with `from_attributes`, so only the fields listed here leave the
server (a `User` never exposes `password_hash`). SQLite drops timezone info, so every timestamp is passed
through `UTCDateTime`, which marks naive values as UTC.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import Role

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _as_utc(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


UTCDateTime = Annotated[datetime, AfterValidator(_as_utc)]


def normalize_email(value: str) -> str:
    value = value.strip().lower()
    if not EMAIL_RE.match(value) or len(value) > 254:
        raise ValueError("Invalid email address")
    return value


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------- auth


class UserOut(ORMModel):
    id: int
    email: str
    name: str
    role: Role


class RegisterIn(BaseModel):
    email: str
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    role: Role = Role.student
    invite_code: str | None = None  # required when role is faculty

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return normalize_email(value)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name must not be blank")
        return value


class LoginIn(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def _lower(cls, value: str) -> str:
        return value.strip().lower()


class TokenOut(BaseModel):
    token: str
    user: UserOut


# ---------------------------------------------------------------- checklists

Stage = Literal["proposal", "midterm", "final", "any"]


class ChecklistItem(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    stage: Stage = "any"
    weight: float = Field(default=1.0, gt=0, le=100)
    evidence: str = Field(default="", max_length=4000)


class ChecklistIn(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,63}$")
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=4000)
    items: list[ChecklistItem] = Field(min_length=1, max_length=100)
    is_default: bool = False

    @model_validator(mode="after")
    def _unique_item_ids(self) -> ChecklistIn:
        ids = [item.id for item in self.items]
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        if duplicates:
            raise ValueError(f"Duplicate checklist item ids: {', '.join(duplicates)}")
        return self


class ChecklistOut(ORMModel):
    id: int
    slug: str
    name: str
    description: str
    items: list[dict[str, Any]]
    is_default: bool
    customized: bool
    updated_at: UTCDateTime
