"""Deterministic HITL approval gate callback (INV-2)."""

from typing import Any

from google.adk.tools import ToolContext
from google.adk.tools.base_tool import BaseTool


def require_architect_approval(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: ToolContext,
) -> dict[str, Any] | None:
    """Block ADR publication unless human architect approval is recorded in Session.state."""
    del args
    if tool.name != "publish_adr_artifact":
        return None

    if tool_context.state.get("hitl_approved") is True:
        return None

    tool_context.state["session_status"] = "awaiting_hitl"
    return {
        "status": "blocked",
        "code": "hitl_approval_required",
        "session_status": "awaiting_hitl",
        "message": (
            "Human architect approval is required before publishing the ADR artifact. "
            "Approve via POST /sessions/{session_id}/approve."
        ),
    }
