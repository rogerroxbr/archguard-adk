"""Optional read-only MCPToolset integration with timeout and graceful degradation (AD-5)."""

import asyncio
from typing import Any

from google.adk.tools import ToolContext

from archguard.callbacks.pii_guardrail import redact_text
from archguard.config import ArchGuardSettings, get_settings
from archguard.schemas import PolicyContext
from archguard.tools.rag_tool import _load_policy_context, _merge_unique

_READ_ONLY_TOOL_PREFIXES = ("read_", "get_", "list_", "search_", "fetch_", "query_")
_QUERY_TOOL_PREFIXES = ("search_", "query_", "read_", "get_", "fetch_")


def _is_read_only_tool(tool: Any, readonly_context: Any = None) -> bool:
    """Enforce read-only scope for MCP tools (AD-5 least privilege)."""
    del readonly_context
    name = getattr(tool, "name", "")
    return isinstance(name, str) and name.startswith(_READ_ONLY_TOOL_PREFIXES)


def get_mcp_toolset(settings: ArchGuardSettings | None = None) -> Any | None:
    """Return a read-only McpToolset when mcp_server_command is configured, else None."""
    resolved_settings = settings or get_settings()
    if not resolved_settings.mcp_server_command:
        return None

    from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
    from google.adk.tools.mcp_tool.mcp_toolset import McpToolset
    from mcp import StdioServerParameters

    connection_params = StdioConnectionParams(
        server_params=StdioServerParameters(
            command=resolved_settings.mcp_server_command,
            args=list(resolved_settings.mcp_server_args),
        ),
        timeout=resolved_settings.mcp_timeout_seconds,
    )
    return McpToolset(
        connection_params=connection_params,
        tool_filter=_is_read_only_tool,
    )


async def _execute_mcp_query(query: str, settings: ArchGuardSettings) -> dict[str, Any]:
    """Execute a read-only query against the configured MCP server."""
    toolset = get_mcp_toolset(settings)
    if toolset is None:
        raise RuntimeError("No read-only MCP server configured.")

    try:
        tools = await toolset.get_tools()
        query_tool = next(
            (
                t
                for t in tools
                if isinstance(getattr(t, "name", None), str)
                and t.name.startswith(_QUERY_TOOL_PREFIXES)
            ),
            None,
        )
        if query_tool is None:
            raise RuntimeError("No read-only query tool available on MCP server.")

        result = await query_tool.run_async(args={"query": query}, tool_context=None)
        if result is None or result == "":
            return {"matched_policies": [], "sources": []}
        if isinstance(result, dict):
            raw_policies = result.get("matched_policies") or result.get("policies") or []
            if isinstance(raw_policies, str):
                policies = [raw_policies] if raw_policies.strip() else []
            else:
                policies = [str(p) for p in raw_policies if str(p).strip()]
            if not policies and isinstance(result.get("content"), list):
                policies = [
                    str(item["text"])
                    if isinstance(item, dict)
                    else str(getattr(item, "text", ""))
                    for item in result["content"]
                    if (isinstance(item, dict) and item.get("text"))
                    or (not isinstance(item, dict) and getattr(item, "text", None))
                ]
            raw_sources = result.get("sources")
            if isinstance(raw_sources, str):
                sources = [raw_sources] if raw_sources.strip() else []
            elif raw_sources:
                sources = [str(s) for s in raw_sources if str(s).strip()]
            else:
                sources = ["mcp:external"] if policies else []
            return {"matched_policies": policies, "sources": sources}
        text_result = str(result).strip()
        if not text_result:
            return {"matched_policies": [], "sources": []}
        return {"matched_policies": [text_result], "sources": ["mcp:external"]}
    finally:
        await toolset.close()


def _record_degraded_gap(
    policy_ctx: PolicyContext,
    gap: str,
    tool_context: ToolContext | None,
    *,
    error: str | None = None,
) -> dict[str, Any]:
    updated_ctx = PolicyContext(
        matched_policies=list(policy_ctx.matched_policies),
        sources=list(policy_ctx.sources),
        mcp_fallback_used=policy_ctx.mcp_fallback_used,
        open_questions=_merge_unique(policy_ctx.open_questions, [gap]),
    )
    if tool_context is not None:
        tool_context.state["policy_context"] = updated_ctx.model_dump()
    payload: dict[str, Any] = {
        "mcp_fallback_used": updated_ctx.mcp_fallback_used,
        "degraded": True,
        "open_questions": list(updated_ctx.open_questions),
    }
    if error is not None:
        payload["error"] = error
    return payload


async def query_mcp_with_fallback(
    query: str,
    tool_context: ToolContext | None = None,
    *,
    settings: ArchGuardSettings | None = None,
) -> dict[str, Any]:
    """Query read-only MCP docs on RAG insufficiency, degrading cleanly on timeout/error."""
    resolved_settings = settings or get_settings()
    cleaned_query = redact_text(query.strip()) if isinstance(query, str) and query.strip() else ""
    policy_ctx = _load_policy_context(tool_context)

    if not cleaned_query:
        return _record_degraded_gap(
            policy_ctx,
            "MCP fallback skipped: empty policy query.",
            tool_context,
        )

    try:
        mcp_result = await asyncio.wait_for(
            _execute_mcp_query(cleaned_query, resolved_settings),
            timeout=resolved_settings.mcp_timeout_seconds,
        )
    except Exception as exc:
        return _record_degraded_gap(
            policy_ctx,
            (
                f"External MCP fallback unavailable ({type(exc).__name__}); "
                "proceeding with local policy context only without inventing norms."
            ),
            tool_context,
            error=type(exc).__name__,
        )

    raw_policies = mcp_result.get("matched_policies") or mcp_result.get("policies") or []
    new_policies = [str(p) for p in raw_policies if str(p).strip()]
    new_sources = [str(s) for s in (mcp_result.get("sources") or []) if str(s).strip()]

    if not new_policies:
        return _record_degraded_gap(
            policy_ctx,
            (
                "External MCP fallback returned no normative matches; "
                "proceeding with local policy context only."
            ),
            tool_context,
        )

    updated_ctx = PolicyContext(
        matched_policies=_merge_unique(policy_ctx.matched_policies, new_policies),
        sources=_merge_unique(policy_ctx.sources, new_sources),
        mcp_fallback_used=True,
        open_questions=list(policy_ctx.open_questions),
    )
    if tool_context is not None:
        tool_context.state["policy_context"] = updated_ctx.model_dump()

    return {
        "mcp_fallback_used": True,
        "degraded": False,
        "matched_policies": new_policies,
        "sources": new_sources,
        "open_questions": list(updated_ctx.open_questions),
    }
