"""Unit and integration tests for local ChromaDB RAG, MCP fallback, and OTel tracing."""

import asyncio
from collections.abc import AsyncGenerator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from google.adk.models import LlmRequest, LlmResponse
from google.adk.models.base_llm import BaseLlm
from google.genai import types
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic import Field, ValidationError

from archguard import runner as runner_module
from archguard.agent import build_root_agent
from archguard.config import ArchGuardSettings
from archguard.runner import run_intake
from archguard.schemas import PolicyContext, ProposalSpec
from archguard.tools import (
    DeterministicHashEmbeddingFunction,
    evaluate_retrieval,
    get_mcp_toolset,
    index_policies,
    query_mcp_with_fallback,
    retrieve_policy,
)
from archguard.tools import mcp_tools as mcp_tools_module
from archguard.tools import rag_tool as rag_tool_module


class _FakeToolContext:
    """Minimal ToolContext stand-in for direct unit testing of ADK tool functions."""

    def __init__(self, initial_state: dict[str, Any] | None = None) -> None:
        self.state: dict[str, Any] = dict(initial_state or {})


class _ToolCallingIntakeLlm(BaseLlm):
    """Fake BaseLlm that simulates ADK function calls before returning ProposalSpec."""

    model: str = "fake-gemini-2.5-flash"
    query: str = "idempotency outbox payments security"
    call_mcp_if_insufficient: bool = True
    captured_requests: list[LlmRequest] = Field(default_factory=list)
    tool_responses_seen: list[dict[str, Any]] = Field(default_factory=list)
    _step: int = 0

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse]:
        del stream
        self.captured_requests.append(llm_request)

        # Record any function responses sent back by ADK Runner.
        for content in llm_request.contents:
            for part in content.parts or []:
                if part.function_response is not None:
                    self.tool_responses_seen.append(
                        {
                            "name": part.function_response.name,
                            "response": dict(part.function_response.response or {}),
                        }
                    )

        if self._step == 0:
            self._step += 1
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part.from_function_call(
                            name="retrieve_policy",
                            args={"query": self.query},
                        )
                    ],
                )
            )
            return

        if self._step == 1:
            self._step += 1
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part.from_function_call(
                            name="evaluate_retrieval",
                            args={},
                        )
                    ],
                )
            )
            return

        if self._step == 2 and self.call_mcp_if_insufficient:
            self._step += 1
            eval_resp = next(
                (
                    r["response"]
                    for r in reversed(self.tool_responses_seen)
                    if r["name"] == "evaluate_retrieval"
                ),
                {},
            )
            if not eval_resp.get("sufficient", False):
                yield LlmResponse(
                    content=types.Content(
                        role="model",
                        parts=[
                            types.Part.from_function_call(
                                name="query_mcp_with_fallback",
                                args={"query": self.query},
                            )
                        ],
                    )
                )
                return

        self._step += 1
        payload = ProposalSpec(
            title="Event-Driven Payments Gateway",
            summary="Async queue intake with transactional outbox and idempotency keys.",
            components=["api-gateway", "payments-worker", "outbox-db"],
            data_flows=["client -> api-gateway -> queue -> payments-worker"],
            non_functional_requirements=["p99 <= 250ms"],
            constraints=["LGPD compliance"],
            open_questions=[],
        )
        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part.from_text(text=payload.model_dump_json())],
            )
        )


@pytest.fixture
def isolated_rag_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ArchGuardSettings:
    """Configure isolated tmp_path ChromaDB with deterministic offline embeddings."""
    chroma_dir = (tmp_path / "chroma_db").as_posix()
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'sessions.db').as_posix()}"

    monkeypatch.setenv("ARCHGUARD_CHROMA_PERSIST_DIR", chroma_dir)
    monkeypatch.setenv("ARCHGUARD_CHROMA_COLLECTION_NAME", "test_policies")
    monkeypatch.setenv("ARCHGUARD_RAG_TOP_K", "3")
    monkeypatch.setenv("ARCHGUARD_RAG_MIN_SCORE", "0.35")
    monkeypatch.setenv("ARCHGUARD_MCP_TIMEOUT_SECONDS", "0.1")
    monkeypatch.setenv("ARCHGUARD_SESSION_DB_URL", db_url)

    ef = DeterministicHashEmbeddingFunction()
    monkeypatch.setattr(rag_tool_module, "get_embedding_function", lambda: ef)
    return ArchGuardSettings()


def test_rag_and_mcp_settings_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARCHGUARD_MCP_SERVER_COMMAND", "   ")
    settings = ArchGuardSettings()
    assert settings.mcp_server_command is None

    monkeypatch.setenv("ARCHGUARD_CHROMA_PERSIST_DIR", "  ")
    with pytest.raises(ValidationError):
        ArchGuardSettings()


def test_local_rag_hit_populates_policy_context_and_passes_evaluation(
    isolated_rag_env: ArchGuardSettings,
) -> None:
    count = index_policies(
        [
            {
                "id": "POL-PAY-01",
                "text": (
                    "All payment workers must enforce idempotency keys and transactional outbox."
                ),
                "source": "policies/payments.md#L12",
            },
            {
                "id": "POL-SEC-02",
                "text": "TLS 1.3 is mandatory for all external ingress gateways.",
                "source": "policies/security.md#L40",
            },
        ],
        settings=isolated_rag_env,
    )
    assert count == 2

    ctx = _FakeToolContext()
    retrieval = retrieve_policy("payment idempotency outbox", tool_context=ctx)  # type: ignore[arg-type]
    assert retrieval["sufficient"] is True
    assert "policies/payments.md#L12" in retrieval["sources"]

    evaluation = evaluate_retrieval(tool_context=ctx)  # type: ignore[arg-type]
    assert evaluation["sufficient"] is True
    assert evaluation["matched_count"] >= 1

    policy_ctx = PolicyContext.model_validate(ctx.state["policy_context"])
    assert "policies/payments.md#L12" in policy_ctx.sources
    assert policy_ctx.mcp_fallback_used is False


def test_empty_collection_returns_insufficient(isolated_rag_env: ArchGuardSettings) -> None:
    del isolated_rag_env
    ctx = _FakeToolContext()
    retrieval = retrieve_policy("unknown domain policy", tool_context=ctx)  # type: ignore[arg-type]
    assert retrieval["matches"] == []
    assert retrieval["sufficient"] is False

    evaluation = evaluate_retrieval(tool_context=ctx)  # type: ignore[arg-type]
    assert evaluation["sufficient"] is False
    assert evaluation["top_score"] == 0.0


async def test_mcp_fallback_succeeds_when_rag_insufficient(
    isolated_rag_env: ArchGuardSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del isolated_rag_env

    async def _fake_mcp_query(query: str, settings: ArchGuardSettings) -> dict[str, Any]:
        del query, settings
        return {
            "matched_policies": ["External norm: PCI-DSS 4.0 requires tokenized PAN storage."],
            "sources": ["mcp://standards/pci-dss-4.0"],
        }

    monkeypatch.setattr(mcp_tools_module, "_execute_mcp_query", _fake_mcp_query)

    ctx = _FakeToolContext()
    retrieve_policy("pci tokenization", tool_context=ctx)  # type: ignore[arg-type]
    assert evaluate_retrieval(tool_context=ctx)["sufficient"] is False  # type: ignore[arg-type]

    fb_result = await query_mcp_with_fallback("pci tokenization", tool_context=ctx)  # type: ignore[arg-type]
    assert fb_result["mcp_fallback_used"] is True
    assert fb_result["degraded"] is False

    policy_ctx = PolicyContext.model_validate(ctx.state["policy_context"])
    assert policy_ctx.mcp_fallback_used is True
    assert "mcp://standards/pci-dss-4.0" in policy_ctx.sources
    assert len(policy_ctx.matched_policies) == 1


@pytest.mark.parametrize("failure_mode", ["timeout", "runtime_error"])
async def test_mcp_timeout_or_error_degrades_cleanly_without_inventing_norms(
    isolated_rag_env: ArchGuardSettings,
    monkeypatch: pytest.MonkeyPatch,
    failure_mode: str,
) -> None:
    index_policies(
        [
            {
                "id": "POL-LOCAL-01",
                "text": "Local baseline: encrypt data at rest.",
                "source": "policies/baseline.md#L1",
            }
        ],
        settings=isolated_rag_env,
    )

    async def _failing_mcp_query(query: str, settings: ArchGuardSettings) -> dict[str, Any]:
        del query, settings
        if failure_mode == "timeout":
            await asyncio.sleep(1.0)
            return {}
        raise RuntimeError("MCP server connection refused")

    monkeypatch.setattr(mcp_tools_module, "_execute_mcp_query", _failing_mcp_query)

    ctx = _FakeToolContext()
    retrieve_policy("encrypt data", tool_context=ctx)  # type: ignore[arg-type]
    fb_result = await query_mcp_with_fallback("external compliance", tool_context=ctx)  # type: ignore[arg-type]

    assert fb_result["degraded"] is True
    assert fb_result["mcp_fallback_used"] is False

    policy_ctx = PolicyContext.model_validate(ctx.state["policy_context"])
    assert policy_ctx.mcp_fallback_used is False
    assert policy_ctx.matched_policies == ["Local baseline: encrypt data at rest."]
    assert len(policy_ctx.open_questions) == 1
    assert "without inventing norms" in policy_ctx.open_questions[0]


def test_get_mcp_toolset_returns_none_by_default_and_enforces_read_only_filter() -> None:
    assert get_mcp_toolset(ArchGuardSettings(mcp_server_command=None)) is None
    assert mcp_tools_module._is_read_only_tool(SimpleNamespace(name="search_docs")) is True
    assert mcp_tools_module._is_read_only_tool(SimpleNamespace(name="read_file")) is True
    assert mcp_tools_module._is_read_only_tool(SimpleNamespace(name="write_file")) is False
    assert mcp_tools_module._is_read_only_tool(SimpleNamespace(name="delete_resource")) is False


async def test_run_intake_with_rag_hit_skips_mcp_and_records_safe_otel_span(
    isolated_rag_env: ArchGuardSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    index_policies(
        [
            {
                "id": "POL-PAY-01",
                "text": "Payment services must use idempotency keys and outbox pattern.",
                "source": "policies/payments.md#L10",
            }
        ],
        settings=isolated_rag_env,
    )

    mcp_called = False

    async def _unexpected_mcp(query: str, settings: ArchGuardSettings) -> dict[str, Any]:
        nonlocal mcp_called
        mcp_called = True
        del query, settings
        return {}

    monkeypatch.setattr(mcp_tools_module, "_execute_mcp_query", _unexpected_mcp)

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(
        runner_module,
        "_TRACER",
        trace.get_tracer("archguard.runner", tracer_provider=provider),
    )

    fake_llm = _ToolCallingIntakeLlm(query="payment idempotency outbox")
    agent = build_root_agent(settings=isolated_rag_env, model=fake_llm)

    session = await run_intake(
        "Proposal by owner@corp.com (CPF 123.456.789-01) for payment idempotency outbox.",
        session_id="sess-rag-hit-001",
        settings=isolated_rag_env,
        agent=agent,
    )

    assert mcp_called is False
    assert "proposal_spec" in session.state
    assert "policy_context" in session.state
    policy_ctx = PolicyContext.model_validate(session.state["policy_context"])
    assert "policies/payments.md#L10" in policy_ctx.sources
    assert policy_ctx.mcp_fallback_used is False

    # Verify PII was redacted before every LLM turn.
    for req in fake_llm.captured_requests:
        sent_text = " ".join(
            part.text
            for content in req.contents
            for part in (content.parts or [])
            if part.text
        )
        assert "123.456.789-01" not in sent_text
        assert "owner@corp.com" not in sent_text

    spans = exporter.get_finished_spans()
    assert len(spans) == 1
    assert spans[0].name == "archguard.intake"
    assert isinstance(spans[0].attributes["archguard.duration_ms"], float)
    assert "123.456.789-01" not in str(dict(spans[0].attributes))
    assert "owner@corp.com" not in str(dict(spans[0].attributes))


async def test_run_intake_with_rag_miss_and_mcp_timeout_degrades_gracefully(
    isolated_rag_env: ArchGuardSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _slow_mcp(query: str, settings: ArchGuardSettings) -> dict[str, Any]:
        del query, settings
        await asyncio.sleep(1.0)
        return {}

    monkeypatch.setattr(mcp_tools_module, "_execute_mcp_query", _slow_mcp)

    fake_llm = _ToolCallingIntakeLlm(query="obscure external regulation")
    agent = build_root_agent(settings=isolated_rag_env, model=fake_llm)

    session = await run_intake(
        "Proposal requiring obscure external regulation compliance.",
        session_id="sess-rag-miss-001",
        settings=isolated_rag_env,
        agent=agent,
    )

    assert "proposal_spec" in session.state
    assert "policy_context" in session.state
    policy_ctx = PolicyContext.model_validate(session.state["policy_context"])
    assert policy_ctx.mcp_fallback_used is False
    assert policy_ctx.matched_policies == []
    assert any("TimeoutError" in q for q in policy_ctx.open_questions)


def test_retrieve_policy_filters_below_threshold_chunks(
    isolated_rag_env: ArchGuardSettings,
) -> None:
    index_policies(
        [
            {
                "id": "POL-LOW-01",
                "text": "Quantum lattice cryptography rotation schedule.",
                "source": "policies/crypto.md#L5",
            }
        ],
        settings=isolated_rag_env,
    )
    high_threshold = ArchGuardSettings(
        chroma_persist_dir=isolated_rag_env.chroma_persist_dir,
        chroma_collection_name=isolated_rag_env.chroma_collection_name,
        rag_min_score=0.99,
    )

    ctx = _FakeToolContext()
    retrieval = retrieve_policy(
        "payments outbox idempotency",
        tool_context=ctx,  # type: ignore[arg-type]
        settings=high_threshold,
    )
    assert retrieval["matches"] == []
    assert retrieval["sources"] == []
    assert retrieval["sufficient"] is False

    policy_ctx = PolicyContext.model_validate(ctx.state["policy_context"])
    assert policy_ctx.matched_policies == []
    assert policy_ctx.sources == []
    assert evaluate_retrieval(tool_context=ctx, settings=high_threshold)["sufficient"] is False  # type: ignore[arg-type]


async def test_execute_mcp_query_extracts_standard_mcp_content_blocks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed = False

    class _FakeQueryTool:
        name = "search_docs"

        async def run_async(self, *, args: dict[str, Any], tool_context: Any) -> dict[str, Any]:
            del args, tool_context
            return {
                "content": [
                    {"type": "text", "text": "NIST 800-53 SC-8 requires transmission protection."},
                    {"type": "image", "data": "ignored"},
                ]
            }

    class _FakeToolset:
        async def get_tools(self) -> list[Any]:
            return [_FakeQueryTool()]

        async def close(self) -> None:
            nonlocal closed
            closed = True

    monkeypatch.setattr(mcp_tools_module, "get_mcp_toolset", lambda _s: _FakeToolset())
    result = await mcp_tools_module._execute_mcp_query(
        "transmission protection",
        ArchGuardSettings(mcp_server_command="npx"),
    )

    assert closed is True
    assert result["matched_policies"] == ["NIST 800-53 SC-8 requires transmission protection."]
    assert result["sources"] == ["mcp:external"]


async def test_non_env_settings_propagate_through_intake_agent_without_direct_mcp_toolset(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ef = DeterministicHashEmbeddingFunction()
    monkeypatch.setattr(rag_tool_module, "get_embedding_function", lambda: ef)

    custom_chroma = (tmp_path / "non_env_chroma").as_posix()
    custom_db = f"sqlite+aiosqlite:///{(tmp_path / 'non_env.db').as_posix()}"
    custom_settings = ArchGuardSettings(
        chroma_persist_dir=custom_chroma,
        chroma_collection_name="custom_non_env_policies",
        rag_min_score=0.35,
        mcp_server_command="npx",
        session_db_url=custom_db,
    )

    index_policies(
        [
            {
                "id": "POL-CUSTOM-01",
                "text": "Custom non-env policy: enforce outbox idempotency.",
                "source": "policies/custom.md#L1",
            }
        ],
        settings=custom_settings,
    )

    fake_llm = _ToolCallingIntakeLlm(query="custom outbox idempotency")
    agent = build_root_agent(settings=custom_settings, model=fake_llm)
    intake = agent.sub_agents[0]
    tool_names = [getattr(t, "__name__", type(t).__name__) for t in intake.tools]
    assert tool_names == ["retrieve_policy", "evaluate_retrieval", "query_mcp_with_fallback"]

    session = await run_intake(
        "Proposal for custom outbox idempotency.",
        session_id="sess-non-env-001",
        settings=custom_settings,
        agent=agent,
    )
    policy_ctx = PolicyContext.model_validate(session.state["policy_context"])
    assert "policies/custom.md#L1" in policy_ctx.sources
    assert policy_ctx.mcp_fallback_used is False


def test_get_mcp_toolset_configured_server_constructs_read_only_toolset() -> None:
    toolset = get_mcp_toolset(
        ArchGuardSettings(
            mcp_server_command="echo",
            mcp_server_args=["ok"],
            mcp_timeout_seconds=2.5,
        )
    )
    assert toolset is not None
    assert callable(toolset.tool_filter)
    assert toolset.tool_filter(SimpleNamespace(name="search_docs")) is True
    assert toolset.tool_filter(SimpleNamespace(name="write_file")) is False


async def test_non_env_settings_propagate_into_mcp_fallback_on_rag_miss(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ef = DeterministicHashEmbeddingFunction()
    monkeypatch.setattr(rag_tool_module, "get_embedding_function", lambda: ef)

    custom_settings = ArchGuardSettings(
        chroma_persist_dir=(tmp_path / "custom_miss_chroma").as_posix(),
        chroma_collection_name="custom_miss_collection",
        session_db_url=f"sqlite+aiosqlite:///{(tmp_path / 'custom_miss.db').as_posix()}",
        mcp_server_command="npx",
        mcp_server_args=["-y", "@modelcontextprotocol/server-docs"],
        mcp_timeout_seconds=0.25,
    )

    received_settings: list[ArchGuardSettings] = []

    async def _capture_mcp(query: str, settings: ArchGuardSettings) -> dict[str, Any]:
        del query
        received_settings.append(settings)
        return {
            "matched_policies": ["External standard via custom settings."],
            "sources": ["mcp://custom-settings/doc"],
        }

    monkeypatch.setattr(mcp_tools_module, "_execute_mcp_query", _capture_mcp)

    fake_llm = _ToolCallingIntakeLlm(query="zero trust external standard")
    agent = build_root_agent(settings=custom_settings, model=fake_llm)

    session = await run_intake(
        "Proposal needing external standard.",
        session_id="sess-custom-mcp-001",
        settings=custom_settings,
        agent=agent,
    )

    assert len(received_settings) == 1
    assert received_settings[0].mcp_server_command == "npx"
    assert received_settings[0].mcp_timeout_seconds == 0.25
    policy_ctx = PolicyContext.model_validate(session.state["policy_context"])
    assert policy_ctx.mcp_fallback_used is True


async def test_outbound_queries_redact_pii_and_empty_mcp_degrades_cleanly(
    isolated_rag_env: ArchGuardSettings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del isolated_rag_env
    seen_queries: list[str] = []

    async def _capture_empty_mcp(query: str, settings: ArchGuardSettings) -> dict[str, Any]:
        del settings
        seen_queries.append(query)
        return {"matched_policies": [], "sources": []}

    monkeypatch.setattr(mcp_tools_module, "_execute_mcp_query", _capture_empty_mcp)

    ctx = _FakeToolContext({"policy_context": None, "_rag_last_scores": None})
    eval_res = evaluate_retrieval(tool_context=ctx)  # type: ignore[arg-type]
    assert eval_res["sufficient"] is False

    fb_res = await query_mcp_with_fallback(
        "Policy for owner@corp.com CPF 123.456.789-01",
        tool_context=ctx,  # type: ignore[arg-type]
    )
    assert len(seen_queries) == 1
    assert "owner@corp.com" not in seen_queries[0]
    assert "123.456.789-01" not in seen_queries[0]
    assert fb_res["degraded"] is True
    assert fb_res["mcp_fallback_used"] is False
