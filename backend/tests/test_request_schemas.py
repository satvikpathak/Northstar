"""Mass assignment: every JSON request body rejects unknown keys (extra="forbid")."""

import inspect
import typing

from fastapi.routing import APIRoute
from pydantic import BaseModel
from sqlmodel import SQLModel

from app.main import app


def _models_in(annotation) -> list[type[BaseModel]]:
    out = []
    for arg in [annotation, *typing.get_args(annotation)]:
        # Table models (User, Project, ...) arrive through Depends, never from the body.
        if inspect.isclass(arg) and issubclass(arg, BaseModel) and not issubclass(arg, SQLModel):
            out.append(arg)
    return out


def _api_routes(routes) -> list[APIRoute]:
    """All APIRoutes, also inside included routers (FastAPI keeps those nested, not flattened)."""
    out: list[APIRoute] = []
    for route in routes:
        if isinstance(route, APIRoute):
            out.append(route)
        elif hasattr(route, "original_router"):
            out += _api_routes(route.original_router.routes)
    return out


def _body_models() -> dict[str, type[BaseModel]]:
    """Every pydantic model an endpoint takes as a parameter (FastAPI reads those from the JSON body)."""
    found: dict[str, type[BaseModel]] = {}
    for route in _api_routes(app.routes):
        hints = typing.get_type_hints(route.endpoint, include_extras=False)
        for name, annotation in hints.items():
            if name == "return":
                continue
            for model in _models_in(annotation):
                found[f"{route.path} {sorted(route.methods)} {name}"] = model
    return found


def _nested(model: type[BaseModel], seen: set) -> list[type[BaseModel]]:
    out = [model]
    seen.add(model)
    for field in model.model_fields.values():
        for arg in [field.annotation, *getattr(field.annotation, "__args__", ())]:
            for inner in [arg, *getattr(arg, "__args__", ())]:
                if inspect.isclass(inner) and issubclass(inner, BaseModel) and inner not in seen:
                    out += _nested(inner, seen)
    return out


def test_there_are_json_bodies_to_check():
    assert len(_body_models()) >= 8


def test_every_request_body_model_forbids_extra_keys():
    loose = []
    for where, model in _body_models().items():
        for m in _nested(model, set()):
            if m.model_config.get("extra") != "forbid":
                loose.append(f"{m.__name__} ({where})")
    assert loose == []


def test_unknown_key_is_a_422(client, student, project):
    res = client.patch(
        f"/api/projects/{project.id}", json={"title": "x", "owner_id": 999}, headers=student.headers
    )
    assert res.status_code == 422


def test_register_cannot_smuggle_fields(client):
    res = client.post(
        "/api/auth/register",
        json={"email": "m@uni.edu", "name": "M", "password": "password123", "id": 1, "password_hash": "x"},
    )
    assert res.status_code == 422


def test_an_edited_plan_with_unknown_keys_is_refused(client, session, student, project):
    from tests.test_proposals import _plan, _proposal

    proposal = _proposal(session, project, "plan", _plan())
    edited = _plan()
    edited["milestones"][0]["owner_id"] = 999  # nested unknown key in the student's edit
    res = client.post(
        f"/api/projects/{project.id}/proposals/{proposal.id}/accept",
        json={"payload": edited},
        headers=student.headers,
    )
    assert res.status_code == 422


def test_the_agents_own_plan_may_carry_extra_keys(client, session, student, project):
    from tests.test_proposals import _plan, _proposal

    plan = _plan()
    plan["milestones"][0]["extra_field_from_agent"] = "ignored"
    proposal = _proposal(session, project, "plan", plan)
    res = client.post(f"/api/projects/{project.id}/proposals/{proposal.id}/accept", headers=student.headers)
    assert res.status_code == 200
