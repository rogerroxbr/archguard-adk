"""Integration tests for intake, config, SQLite persistence, and OTel tracing."""

from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from google.adk.agents import SequentialAgent
from google.adk.models import LlmRequest, LlmResponse
from google.adk.models.base_llm import BaseLlm
from google.genai import types
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic import Field, ValidationError

from archguard import runner as runner_module
from archguard.agent import (
    build_intake_agent,
    intake_and_research_agent,
    root_agent,
)
from archguard.callbacks.pii_guardrail import redact_pii_before_model
from archguard.config import ArchGuardSettings
from archguard.runner import create_runner, create_session_service, run_intake
from archguard.schemas import ProposalSpec


class _FakeIntakeLlm(BaseLlm):
    """Deterministic fake BaseLlm that records received requests without network calls."""

    model: str = "fake-gemini-2.5-flash"
    captured_requests: list[LlmRequest] = Field(default_factory=list)

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse]:
        del stream
        self.captured_requests.append(llm_request)
        payload = ProposalSpec(
            title="Event-Driven Payments Gateway",
            summary="Migrate synchronous payment intake to an async queue with idempotency.",
            components=["api-gateway", "payments-worker", "sqlite-outbox"],
            data_flows=["client -> api-gateway -> queue -> payments-worker"],
            non_functional_requirements=["p99 <= 250ms", "99.95% availability"],
            constraints=["LGPD compliance", "Zero PII in logs"],
            open_questions=[],
        )
        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part.from_text(text=payload.model_dump_json())],
            )
        )


def test_orchestrator_structure_and_guardrail_attachment() -> None:
    assert isinstance(root_agent, SequentialAgent)
    assert root_agent.sub_agents[0].name == intake_and_research_agent.name
    assert intake_and_research_agent.before_model_callback is redact_pii_before_model
    assert intake_and_research_agent.output_schema is ProposalSpec
    assert intake_and_research_agent.output_key == "proposal_spec"


def test_settings_resolve_from_env_and_reject_blank_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ARCHGUARD_MODEL_FAST", raising=False)
    monkeypatch.delenv("ARCHGUARD_MODEL_REASONING", raising=False)
    defaults = ArchGuardSettings(_env_file=None)
    assert defaults.model_fast == "gemini-3.5-flash-lite"
    assert defaults.model_reasoning == "gemini-3.5-flash-lite"

    monkeypatch.setenv("ARCHGUARD_MODEL_FAST", "gemini-2.5-flash-lite")
    monkeypatch.setenv("ARCHGUARD_MODEL_REASONING", "gemini-2.5-pro-preview")
    settings = ArchGuardSettings()
    assert settings.model_fast == "gemini-2.5-flash-lite"
    assert settings.model_reasoning == "gemini-2.5-pro-preview"

    monkeypatch.setenv("ARCHGUARD_MODEL_FAST", "   ")
    with pytest.raises(ValidationError):
        ArchGuardSettings()


def test_proposal_spec_rejects_malformed_input() -> None:
    with pytest.raises(ValidationError):
        ProposalSpec(title="   ", summary="Valid summary")


def test_create_session_service_raises_on_invalid_db_url() -> None:
    bad_settings = ArchGuardSettings(session_db_url="not-a-valid-db-url")
    with pytest.raises(RuntimeError, match="Failed to initialize DatabaseSessionService"):
        create_session_service(bad_settings)


def test_create_runner_uses_custom_settings_when_agent_is_none(tmp_path: Path) -> None:
    custom_settings = ArchGuardSettings(
        model_fast="gemini-2.5-flash-custom",
        session_db_url=f"sqlite+aiosqlite:///{(tmp_path / 'custom.db').as_posix()}",
    )
    runner = create_runner(settings=custom_settings)
    assert isinstance(runner.agent, SequentialAgent)
    assert runner.agent.sub_agents[0].model == "gemini-2.5-flash-custom"


async def test_empty_or_whitespace_input_fails_fast_without_llm_call(tmp_path: Path) -> None:
    fake_llm = _FakeIntakeLlm()
    agent = build_intake_agent(model=fake_llm)
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'empty_check.db').as_posix()}"
    settings = ArchGuardSettings(session_db_url=db_url)

    for blank in ("", "   \n\t  "):
        with pytest.raises(ValueError, match="non-empty"):
            await run_intake(
                blank,
                session_id="sess-empty",
                settings=settings,
                agent=agent,
            )

    assert len(fake_llm.captured_requests) == 0


async def test_intake_persists_proposal_spec_in_sqlite_and_records_safe_otel_span(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(
        runner_module,
        "_TRACER",
        trace.get_tracer("archguard.runner", tracer_provider=provider),
    )

    fake_llm = _FakeIntakeLlm()
    agent = build_intake_agent(model=fake_llm)
    db_path = tmp_path / "archguard_test.db"
    settings = ArchGuardSettings(session_db_url=f"sqlite+aiosqlite:///{db_path.as_posix()}")

    raw_proposal = (
        "# Proposal: Event-Driven Payments Gateway\n"
        "Owner: architect@corp-example.com (CPF 123.456.789-01)\n"
        "Legacy token: Bearer top_secret_bearer_123456\n"
        "We will decouple payment intake using an async queue."
    )

    session = await run_intake(
        raw_proposal,
        session_id="sess-payments-001",
        user_id="user-arch-1",
        settings=settings,
        agent=agent,
    )

    assert session is not None
    assert "proposal_spec" in session.state
    spec = ProposalSpec.model_validate(session.state["proposal_spec"])
    assert spec.title == "Event-Driven Payments Gateway"

    # Verify PII was redacted before the model ever saw the request.
    assert len(fake_llm.captured_requests) == 1
    sent_text = " ".join(
        part.text
        for content in fake_llm.captured_requests[0].contents
        for part in (content.parts or [])
        if part.text
    )
    assert "123.456.789-01" not in sent_text
    assert "architect@corp-example.com" not in sent_text
    assert "top_secret_bearer_123456" not in sent_text

    # Reload session from a fresh DatabaseSessionService pointing to the same SQLite file.
    reloaded_service = create_session_service(settings)
    reloaded_session = await reloaded_service.get_session(
        app_name="archguard",
        user_id="user-arch-1",
        session_id="sess-payments-001",
    )
    assert reloaded_session is not None
    reloaded_spec = ProposalSpec.model_validate(reloaded_session.state["proposal_spec"])
    assert reloaded_spec == spec

    # Verify OpenTelemetry span recorded latency without raw proposal text or PII.
    spans = exporter.get_finished_spans()
    assert len(spans) == 1
    span = spans[0]
    assert span.name == "archguard.intake"
    assert span.attributes is not None
    assert span.attributes["archguard.stage"] == "intake"
    assert span.attributes["archguard.session_id"] == "sess-payments-001"
    assert isinstance(span.attributes["archguard.duration_ms"], float)
    serialized_attrs = str(dict(span.attributes))
    assert "123.456.789-01" not in serialized_attrs
    assert "architect@corp-example.com" not in serialized_attrs
    assert "top_secret_bearer_123456" not in serialized_attrs
    assert "Event-Driven Payments Gateway" not in serialized_attrs


def test_policy_context_defaults_and_fields() -> None:
    from archguard.schemas import PolicyContext

    ctx = PolicyContext(
        matched_policies=["POL-SEC-01"],
        sources=["policies/security.md#L10"],
        mcp_fallback_used=False,
    )
    assert ctx.matched_policies == ["POL-SEC-01"]
    assert ctx.open_questions == []


async def test_run_intake_rejects_blank_identifiers(tmp_path: Path) -> None:
    fake_llm = _FakeIntakeLlm()
    agent = build_intake_agent(model=fake_llm)
    settings = ArchGuardSettings(
        session_db_url=f"sqlite+aiosqlite:///{(tmp_path / 'ids.db').as_posix()}"
    )

    with pytest.raises(ValueError, match="session_id"):
        await run_intake("Valid proposal", session_id="   ", settings=settings, agent=agent)

    with pytest.raises(ValueError, match="user_id"):
        await run_intake(
            "Valid proposal",
            session_id="sess-1",
            user_id="  ",
            settings=settings,
            agent=agent,
        )


async def test_run_intake_raises_when_proposal_spec_missing_and_records_no_exception_events(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _EmptyOutputLlm(BaseLlm):
        model: str = "fake-empty"

        async def generate_content_async(
            self, llm_request: LlmRequest, stream: bool = False
        ) -> AsyncGenerator[LlmResponse]:
            del llm_request, stream
            yield LlmResponse(
                content=types.Content(role="model", parts=[types.Part.from_text(text="")])
            )

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(
        runner_module,
        "_TRACER",
        trace.get_tracer("archguard.runner", tracer_provider=provider),
    )

    agent = build_intake_agent(model=_EmptyOutputLlm())
    settings = ArchGuardSettings(
        session_db_url=f"sqlite+aiosqlite:///{(tmp_path / 'missing_spec.db').as_posix()}"
    )

    with pytest.raises(RuntimeError, match="proposal_spec"):
        await run_intake(
            "Proposal with secret CPF 123.456.789-01",
            session_id="sess-missing",
            settings=settings,
            agent=agent,
        )

    spans = exporter.get_finished_spans()
    assert len(spans) == 1
    assert len(spans[0].events) == 0
    assert "123.456.789-01" not in str(dict(spans[0].attributes or {}))


async def test_run_intake_defaults_to_intake_agent_when_agent_is_none(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_llm = _FakeIntakeLlm()
    monkeypatch.setattr(
        runner_module,
        "build_intake_agent",
        lambda settings=None: build_intake_agent(settings=settings, model=fake_llm),
    )
    settings = ArchGuardSettings(
        session_db_url=f"sqlite+aiosqlite:///{(tmp_path / 'default_intake.db').as_posix()}"
    )

    session = await run_intake(
        "Valid proposal for default intake-only execution.",
        session_id="sess-default-intake",
        settings=settings,
    )

    assert len(fake_llm.captured_requests) == 1
    assert "proposal_spec" in session.state
    assert "arch_review" not in session.state
    assert "sec_review" not in session.state
    assert "finops_review" not in session.state
