"""The mentor's delegate tool. Its execution lives in the runtime, which streams the child run's events."""

from __future__ import annotations

from typing import Any

from app.agents.tools.registry import ToolContext, ToolError, ToolOutput, obj, string, tool

DELEGATE_TARGETS = ["scope", "datasets", "planner", "reviewer"]


@tool(
    "delegate",
    "Hand a focused task to a specialist agent and get its final answer back. scope: refine the idea into a "
    "SMART scope proposal. datasets: find and verify datasets and prior work. planner: build and schedule a "
    "milestone plan proposal. reviewer: review the latest submission against the checklist. Write the task "
    "as a complete brief: the goal, relevant facts from the conversation and what to return.",
    obj(
        {
            "agent": string("Specialist to run.", DELEGATE_TARGETS),
            "task": string("Self-contained brief for the specialist."),
        }
    ),
)
async def delegate(ctx: ToolContext, args: dict[str, Any]) -> ToolOutput:
    raise ToolError("delegate can only run inside the agent runtime")
