"""Versioned ADR artifact publisher tool backed by ADK ArtifactService."""

import logging
from pathlib import Path
from typing import Any

from google.adk.tools import ToolContext
from google.genai import types

from archguard.logging import log_event
from archguard.schemas import ADRDocument, validate_state_model

_LOGGER = logging.getLogger(__name__)


def render_adr_markdown(adr: ADRDocument) -> str:
    """Render an ADRDocument into a clean Markdown document."""
    lines = [
        f"# {adr.title}",
        "",
        f"**Status:** {adr.status}",
        "",
        "## Context",
        "",
        adr.context,
        "",
        "## Decision",
        "",
        adr.decision,
    ]

    if adr.consequences:
        lines.extend(["", "## Consequences", ""])
        lines.extend(f"- {item}" for item in adr.consequences)

    if adr.alternatives_considered:
        lines.extend(["", "## Alternatives Considered", ""])
        lines.extend(f"- {item}" for item in adr.alternatives_considered)

    if adr.risks:
        lines.extend(["", "## Risks", ""])
        for risk in adr.risks:
            sources = ", ".join(risk.sources) if risk.sources else "none"
            mitigation = risk.mitigation or "none"
            lines.append(
                f"- **[{risk.severity}] {risk.title}**: {risk.description} "
                f"(Mitigation: {mitigation}; Sources: {sources})"
            )

    if adr.policy_references:
        lines.extend(["", "## Policy References", ""])
        lines.extend(f"- {ref}" for ref in adr.policy_references)

    if adr.open_questions:
        lines.extend(["", "## Open Questions", ""])
        lines.extend(f"- {question}" for question in adr.open_questions)

    lines.append("")
    return "\n".join(lines)


def _sanitize_artifact_filename(raw_filename: object, *, default: str = "adr.md") -> str:
    if not isinstance(raw_filename, str):
        return default
    candidate = raw_filename.strip()
    if not candidate:
        return default
    if "/" in candidate or "\\" in candidate or candidate in {".", ".."}:
        raise ValueError("filename must be a plain file name without path separators.")
    if Path(candidate).name != candidate:
        raise ValueError("filename must be a plain file name without path traversal.")
    return candidate


async def publish_adr_artifact(
    tool_context: ToolContext,
    filename: str = "adr.md",
) -> dict[str, Any]:
    """Persist the approved ADRDocument as a versioned artifact via ADK ArtifactService."""
    if tool_context.state.get("hitl_approved") is not True:
        raise PermissionError(
            "Cannot publish ADR artifact without hitl_approved=True in Session.state (INV-2)."
        )

    raw_adr = tool_context.state.get("adr_draft")
    if raw_adr is None:
        raise ValueError("Session.state['adr_draft'] is required before publishing.")

    adr_draft = validate_state_model(raw_adr, ADRDocument)
    accepted_adr = adr_draft.model_copy(update={"status": "Accepted"})
    state_filename = tool_context.state.get("target_artifact_filename")
    if (
        (filename is None or filename == "adr.md")
        and isinstance(state_filename, str)
        and state_filename.strip()
    ):
        resolved_filename = _sanitize_artifact_filename(state_filename)
    else:
        resolved_filename = _sanitize_artifact_filename(filename)
    markdown_payload = render_adr_markdown(accepted_adr).encode("utf-8")

    version = await tool_context.save_artifact(
        filename=resolved_filename,
        artifact=types.Part.from_bytes(data=markdown_payload, mime_type="text/markdown"),
    )

    tool_context.state["adr_draft"] = accepted_adr.model_dump()
    tool_context.state["session_status"] = "completed"
    tool_context.state["published_artifact"] = {
        "filename": resolved_filename,
        "version": version,
    }
    log_event(
        _LOGGER,
        "adr.published",
        filename=resolved_filename,
        version=version,
        size_bytes=len(markdown_payload),
    )
    return {
        "status": "published",
        "filename": resolved_filename,
        "version": version,
        "adr_status": accepted_adr.status,
        "session_status": "completed",
    }
