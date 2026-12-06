"""Deterministic HITL approval gate callback (INV-2)."""

import logging
from typing import Any

from google.adk.tools import ToolContext
from google.adk.tools.base_tool import BaseTool

from archguard.logging import log_event

_LOGGER = logging.getLogger(__name__)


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
        log_event(_LOGGER, "hitl.allowed", tool_name=tool.name)
        return None

    tool_context.state["session_status"] = "awaiting_hitl"
    log_event(
        _LOGGER,
        "hitl.blocked",
        level=logging.WARNING,
        tool_name=tool.name,
        session_status="awaiting_hitl",
    )
    return {
        "status": "blocked",
        "code": "hitl_approval_required",
        "session_status": "awaiting_hitl",
        "message": (
            "Human architect approval is required before publishing the ADR artifact. "
            "Approve via POST /sessions/{session_id}/approve."
        ),
    }
