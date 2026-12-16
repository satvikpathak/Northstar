"""Tool registry: tool name -> description, strict JSON schema, handler and approval flag.

Tools register themselves with the ``@tool`` decorator in their own modules; ``load_builtin_tools()`` imports
those modules once. The runtime validates every model-supplied input against the schema before calling the
handler, and a handler signals a recoverable failure by raising ``ToolError`` (returned to the model as an
``is_error`` tool result).

Called by: every app/agents/tools/*.py (the @tool decorator), app.agents.runtime, app.api.agents_routes,
    app.api.public.
Calls: imports the modules in BUILTIN_TOOL_MODULES so their tools register.
"""

from __future__ import annotations

import importlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from sqlmodel import Session

from app.models import Project

BUILTIN_TOOL_MODULES: tuple[str, ...] = (
    "app.agents.tools.project",
    "app.agents.tools.web",
    "app.agents.tools.huggingface",
    "app.agents.tools.papers",
    "app.agents.tools.library",
    "app.agents.tools.github",
    "app.agents.tools.review",
    "app.agents.tools.planning",
    "app.agents.tools.delegate",
    "app.agents.tools.evidence",
    "app.agents.tools.classify",
)


class ToolError(Exception):
    """A failure the model should see and can recover from (bad input, not found, upstream error)."""


@dataclass
class ToolContext:
    """What a tool handler may use. One per agent run."""

    session: Session
    project: Project | None
    run_id: int | None
    agent: str
    depth: int = 0
    extra: dict[str, Any] = field(default_factory=dict)  # e.g. review_id, submission_id, checklist_id
    state: dict[str, Any] = field(default_factory=dict)  # per-run scratch space (e.g. the last schedule)
    events: list[dict[str, Any]] = field(default_factory=list)  # SSE events to emit after the tool returns

    def emit(self, event_type: str, data: dict[str, Any]) -> None:
        self.events.append({"type": event_type, "data": data})

    def require_project(self) -> Project:
        if self.project is None:
            raise ToolError("This tool needs a project, but the run has none.")
        return self.project


@dataclass
class ToolOutput:
    output: Any  # JSON-serialisable; sent to the model
    summary: str  # one line for the trace UI


Handler = Callable[[ToolContext, dict[str, Any]], Awaitable[ToolOutput]]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Handler
    requires_approval: bool = False

    def definition(self) -> dict[str, Any]:
        """The tool as sent to the Messages API (strict schema)."""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
            "strict": True,  # the API guarantees the model's tool input matches input_schema
        }


_REGISTRY: dict[str, ToolSpec] = {}
_loaded = False


def tool(
    name: str, description: str, input_schema: dict[str, Any], *, requires_approval: bool = False
) -> Callable[[Handler], Handler]:
    def decorator(handler: Handler) -> Handler:
        if name in _REGISTRY:
            raise ValueError(f"Tool {name!r} is registered twice")
        _REGISTRY[name] = ToolSpec(name, description, input_schema, handler, requires_approval)
        return handler

    return decorator


def load_builtin_tools() -> None:
    global _loaded
    if _loaded:
        return
    for module in BUILTIN_TOOL_MODULES:
        importlib.import_module(module)
    _loaded = True


def all_tools() -> dict[str, ToolSpec]:
    load_builtin_tools()
    return dict(_REGISTRY)


def get_tool(name: str) -> ToolSpec | None:
    load_builtin_tools()
    return _REGISTRY.get(name)


def list_tools() -> list[dict[str, Any]]:
    """Public description of every tool, for GET /admin/tools."""
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "requires_approval": spec.requires_approval,
            "input_schema": spec.input_schema,
        }
        for spec in sorted(all_tools().values(), key=lambda s: s.name)
    ]


def tool_definitions(names: list[str]) -> list[dict[str, Any]]:
    """API tool definitions for ``names`` in a stable (sorted) order so the prompt cache prefix is stable."""
    tools = all_tools()
    return [tools[n].definition() for n in sorted(set(names)) if n in tools]


# ---------------------------------------------------------------- input validation

_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "null": (type(None),),
}


def _type_ok(value: Any, expected: str) -> bool:
    if expected in ("integer", "number") and isinstance(value, bool):
        return False
    if expected == "integer" and isinstance(value, float):
        return value.is_integer()
    return isinstance(value, _TYPES[expected])


def validate_input(schema: dict[str, Any], value: Any, path: str = "input") -> list[str]:
    """Validate ``value`` against the JSON-schema subset our tools use. Returns a list of problems."""
    errors: list[str] = []
    expected = schema.get("type")
    if expected is not None:
        options = expected if isinstance(expected, list) else [expected]
        if not any(_type_ok(value, t) for t in options):
            return [f"{path} must be of type {' or '.join(options)}"]
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path} must be one of {schema['enum']}")
    if isinstance(value, dict):
        props: dict[str, Any] = schema.get("properties", {})
        for req in schema.get("required", []):
            if req not in value:
                errors.append(f"{path}.{req} is required")
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    errors.append(f"{path}.{key} is not allowed")
        for key, sub in props.items():
            if key in value:
                errors.extend(validate_input(sub, value[key], f"{path}.{key}"))
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            errors.extend(validate_input(schema["items"], item, f"{path}[{i}]"))
    return errors


# ---------------------------------------------------------------- schema helpers


def obj(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    """A strict object schema (additionalProperties false; ``required`` defaults to every property)."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties) if required is None else required,
        "additionalProperties": False,
    }


def string(description: str, enum: list[str] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "string", "description": description}
    if enum:
        schema["enum"] = enum
    return schema


def integer(description: str) -> dict[str, Any]:
    return {"type": "integer", "description": description}


def number(description: str) -> dict[str, Any]:
    return {"type": "number", "description": description}


def boolean(description: str) -> dict[str, Any]:
    return {"type": "boolean", "description": description}


def array(items: dict[str, Any], description: str) -> dict[str, Any]:
    return {"type": "array", "items": items, "description": description}
