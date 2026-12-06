"""Unit and integration tests for Story 2.1 parallel specialist review squad."""

from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from google.adk.agents import LlmAgent, ParallelAgent, SequentialAgent
from google.adk.models import LlmRequest, LlmResponse
from google.adk.models.base_llm import BaseLlm
from google.adk.runners import Runner
from google.genai import types
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode
from pydantic import Field, ValidationError

from archguard import agent as agent_module
from archguard.agent import (
    adr_publisher,
    adr_synthesis_loop,
    build_parallel_review_squad,
    build_root_agent,
    intake_and_research_agent,
    parallel_review_squad,
    root_agent,
)
from archguard.callbacks.pii_guardrail import redact_pii_before_model
from archguard.config import ArchGuardSettings
from archguard.runner import create_session_service
from archguard.schemas import (
    ADRDocument,
    ADRRisk,
    CriticVerdict,
    ProposalSpec,
    ReviewFinding,
    SpecialistReview,
)


def _make_specialist_review(specialist: str) -> SpecialistReview:
    return SpecialistReview(
        specialist=specialist,
        summary=f"{specialist} review completed for event-driven payments.",
        findings=[
            ReviewFinding(
                severity="P1",
                title=f"{specialist} control check",
                description=f"Key {specialist} consideration identified in proposal.",
                recommendation=f"Apply {specialist} mitigation before production rollout.",
                policy_references=["POL-ARCH-01"],
            )
        ],
        recommendations=[f"Document {specialist} decision in ADR."],
        policy_references=["POL-ARCH-01"],
        open_questions=[],
    )


class _RoutingFakeLlm(BaseLlm):
    """Fake BaseLlm that inspects system instruction to return ProposalSpec or SpecialistReview."""

    model: str = "fake-router-llm"
    captured_requests: list[LlmRequest] = Field(default_factory=list)
    malformed_for_specialist: str | None = None

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse]:
        del stream
        self.captured_requests.append(llm_request)
        sys_instruction = str(getattr(llm_request.config, "system_instruction", "") or "")

        if "Arquitetura de Sistemas" in sys_instruction:
            specialist = "architecture"
        elif "Segurança e Conformidade" in sys_instruction:
            specialist = "security_compliance"
        elif "FinOps" in sys_instruction:
            specialist = "finops"
        elif "redator de ADR" in sys_instruction:
            adr = ADRDocument(
                title="ADR: Event-Driven Payments Gateway",
                context="Async queue intake with transactional outbox.",
                decision="Adopt outbox pattern with idempotent consumers.",
                consequences=["Improved reliability under broker retries."],
                risks=[
                    ADRRisk(
                        severity="P1",
                        title="Outbox lag",
                        description="Queue backlog under peak load.",
                        mitigation="Autoscale workers and alert on lag.",
                        sources=["POL-ARCH-01"],
                    )
                ],
                policy_references=["POL-ARCH-01"],
            )
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text=adr.model_dump_json())],
                )
            )
            return
        elif "Quality Gate Critic" in sys_instruction:
            verdict = CriticVerdict(
                approved=True,
                summary="All P0/P1 risks are grounded with mitigations and sources.",
            )
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text=verdict.model_dump_json())],
                )
            )
            return
        elif "publicador de ADR" in sys_instruction:
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text="Session awaiting HITL approval.")],
                )
            )
            return
        else:
            payload = ProposalSpec(
                title="Event-Driven Payments Gateway",
                summary="Async queue intake with transactional outbox.",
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
            return

        if self.malformed_for_specialist == specialist:
            text = '{"invalid": "missing required SpecialistReview fields"}'
        else:
            text = _make_specialist_review(specialist).model_dump_json()

        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part.from_text(text=text)],
            )
        )


def test_review_finding_and_specialist_review_validation() -> None:
    review = _make_specialist_review("architecture")
    assert review.findings[0].severity == "P1"

    for level in ("P0", "P1", "P2", "P3"):
        finding = ReviewFinding(
            severity=level,  # type: ignore[arg-type]
            title="Valid title",
            description="Valid description",
            recommendation="Valid recommendation",
        )
        assert finding.severity == level

    with pytest.raises(ValidationError):
        ReviewFinding(
            severity="P4",  # type: ignore[arg-type]
            title="Invalid severity",
            description="Desc",
            recommendation="Rec",
        )

    with pytest.raises(ValidationError):
        ReviewFinding(
            severity="P0",
            title="   ",
            description="Desc",
            recommendation="Rec",
        )

    with pytest.raises(ValidationError):
        SpecialistReview(specialist="   ", summary="Valid summary")

    with pytest.raises(ValidationError):
        SpecialistReview(specialist="unknown_domain", summary="Valid summary")  # type: ignore[arg-type]


def test_parallel_review_squad_structure_guardrails_and_tier_routing() -> None:
    assert isinstance(root_agent, SequentialAgent)
    assert [a.name for a in root_agent.sub_agents] == [
        intake_and_research_agent.name,
        parallel_review_squad.name,
        adr_synthesis_loop.name,
        adr_publisher.name,
    ]
    assert isinstance(parallel_review_squad, ParallelAgent)

    specialists = {a.name: a for a in parallel_review_squad.sub_agents}
    assert set(specialists) == {
        "architecture_reviewer",
        "security_compliance_reviewer",
        "finops_reviewer",
    }

    expected_keys = {
        "architecture_reviewer": "arch_review",
        "security_compliance_reviewer": "sec_review",
        "finops_reviewer": "finops_review",
    }
    for name, agent in specialists.items():
        assert isinstance(agent, LlmAgent)
        assert agent.before_model_callback is redact_pii_before_model
        assert agent.output_schema is SpecialistReview
        assert agent.output_key == expected_keys[name]

    custom_settings = ArchGuardSettings(
        model_fast="gemini-2.5-flash-custom",
        model_reasoning="gemini-2.5-pro-custom",
    )
    custom_root = build_root_agent(settings=custom_settings)
    custom_squad = custom_root.sub_agents[1]
    assert isinstance(custom_squad, ParallelAgent)
    tier_map = {a.name: a.model for a in custom_squad.sub_agents}
    assert tier_map["architecture_reviewer"] == "gemini-2.5-pro-custom"
    assert tier_map["security_compliance_reviewer"] == "gemini-2.5-pro-custom"
    assert tier_map["finops_reviewer"] == "gemini-2.5-flash-custom"


async def test_root_agent_runs_intake_then_parallel_specialists_and_records_safe_otel_span(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(
        agent_module,
        "_TRACER",
        trace.get_tracer("archguard.agent", tracer_provider=provider),
    )

    fake_llm = _RoutingFakeLlm()
    root = build_root_agent(model=fake_llm)
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'e2e_squad.db').as_posix()}"
    session_service = create_session_service(ArchGuardSettings(session_db_url=db_url))

    try:
        runner = Runner(
            app_name="archguard",
            agent=root,
            session_service=session_service,
            auto_create_session=True,
        )
        raw_proposal = (
            "Proposal: Event-Driven Payments Gateway\n"
            "Contact: sec-lead@corp-example.com | CPF 123.456.789-01\n"
            "Token: Bearer secret_bearer_token_999\n"
            "API key: sk-1234567890abcdef1234567890abcdef\n"
        )
        content = types.Content(
            role="user",
            parts=[types.Part.from_text(text=raw_proposal)],
        )
        async for _ in runner.run_async(
            user_id="user-1",
            session_id="sess-e2e-squad-001",
            new_message=content,
        ):
            pass

        session = await session_service.get_session(
            app_name="archguard",
            user_id="user-1",
            session_id="sess-e2e-squad-001",
        )
        assert session is not None
        ProposalSpec.model_validate(session.state["proposal_spec"])

        for key, expected_role in (
            ("arch_review", "architecture"),
            ("sec_review", "security_compliance"),
            ("finops_review", "finops"),
        ):
            assert key in session.state
            parsed = SpecialistReview.model_validate(session.state[key])
            assert parsed.specialist == expected_role

        assert len(fake_llm.captured_requests) == 7
        for req in fake_llm.captured_requests:
            sent_text = " ".join(
                part.text
                for msg in req.contents
                for part in (msg.parts or [])
                if part.text
            )
            sys_instruction = str(getattr(req.config, "system_instruction", "") or "")
            combined = f"{sent_text} {sys_instruction}"
            assert "123.456.789-01" not in combined
            assert "sec-lead@corp-example.com" not in combined
            assert "secret_bearer_token_999" not in combined
            assert "sk-1234567890abcdef1234567890abcdef" not in combined

        spans = [s for s in exporter.get_finished_spans() if s.name == "archguard.parallel_review"]
        assert len(spans) == 1
        span = spans[0]
        assert span.attributes is not None
        assert span.attributes["archguard.stage"] == "parallel_review"
        assert span.attributes["archguard.session_id"] == "sess-e2e-squad-001"
        assert isinstance(span.attributes["archguard.duration_ms"], float)
        assert span.attributes["archguard.duration_ms"] >= 0.0
        assert len(span.events) == 0

        serialized_attrs = str(dict(span.attributes))
        assert "123.456.789-01" not in serialized_attrs
        assert "sec-lead@corp-example.com" not in serialized_attrs
        assert "secret_bearer_token_999" not in serialized_attrs
        assert "Event-Driven Payments Gateway" not in serialized_attrs
    finally:
        await session_service.db_engine.dispose()


async def test_isolated_parallel_squad_works_without_policy_context_and_redacts_state_pii(
    tmp_path: Path,
) -> None:
    fake_llm = _RoutingFakeLlm()
    squad = build_parallel_review_squad(model=fake_llm)
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'isolated_squad.db').as_posix()}"
    session_service = create_session_service(ArchGuardSettings(session_db_url=db_url))

    try:
        pii_spec = ProposalSpec(
            title="Payments Gateway",
            summary=(
                "Owner architect@corp-example.com CPF 123.456.789-01 "
                "using Bearer secret_token_abc123 and key AIzaSyD1234567890abcdef1234567890abcd."
            ),
            components=["api-gateway"],
        )
        await session_service.create_session(
            app_name="archguard",
            user_id="user-2",
            session_id="sess-isolated-001",
            state={"proposal_spec": pii_spec.model_dump()},
        )

        runner = Runner(
            app_name="archguard",
            agent=squad,
            session_service=session_service,
        )
        trigger = types.Content(
            role="user",
            parts=[types.Part.from_text(text="Run specialist reviews.")],
        )
        async for _ in runner.run_async(
            user_id="user-2",
            session_id="sess-isolated-001",
            new_message=trigger,
        ):
            pass

        session = await session_service.get_session(
            app_name="archguard",
            user_id="user-2",
            session_id="sess-isolated-001",
        )
        assert session is not None
        assert SpecialistReview.model_validate(session.state["arch_review"]).specialist == (
            "architecture"
        )
        assert SpecialistReview.model_validate(session.state["sec_review"]).specialist == (
            "security_compliance"
        )
        assert SpecialistReview.model_validate(session.state["finops_review"]).specialist == (
            "finops"
        )

        assert len(fake_llm.captured_requests) == 3
        for req in fake_llm.captured_requests:
            sys_instruction = str(getattr(req.config, "system_instruction", "") or "")
            assert "123.456.789-01" not in sys_instruction
            assert "architect@corp-example.com" not in sys_instruction
            assert "secret_token_abc123" not in sys_instruction
            assert "AIzaSyD1234567890abcdef1234567890abcd" not in sys_instruction
    finally:
        await session_service.db_engine.dispose()


async def test_parallel_squad_raises_validation_error_on_malformed_specialist_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(
        agent_module,
        "_TRACER",
        trace.get_tracer("archguard.agent", tracer_provider=provider),
    )

    fake_llm = _RoutingFakeLlm(malformed_for_specialist="finops")
    squad = build_parallel_review_squad(model=fake_llm)
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'malformed_squad.db').as_posix()}"
    session_service = create_session_service(ArchGuardSettings(session_db_url=db_url))

    try:
        await session_service.create_session(
            app_name="archguard",
            user_id="user-3",
            session_id="sess-malformed-001",
            state={
                "proposal_spec": ProposalSpec(
                    title="Payments",
                    summary="Valid summary",
                ).model_dump()
            },
        )
        runner = Runner(
            app_name="archguard",
            agent=squad,
            session_service=session_service,
        )
        trigger = types.Content(
            role="user",
            parts=[types.Part.from_text(text="Run specialist reviews.")],
        )
        with pytest.raises(ValidationError):
            async for _ in runner.run_async(
                user_id="user-3",
                session_id="sess-malformed-001",
                new_message=trigger,
            ):
                pass

        spans = [s for s in exporter.get_finished_spans() if s.name == "archguard.parallel_review"]
        assert len(spans) == 1
        assert spans[0].attributes is not None
        assert isinstance(spans[0].attributes["archguard.duration_ms"], float)
        assert len(spans[0].events) == 0
    finally:
        await session_service.db_engine.dispose()


async def test_parallel_squad_requires_proposal_spec_and_marks_error_span(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(
        agent_module,
        "_TRACER",
        trace.get_tracer("archguard.agent", tracer_provider=provider),
    )

    fake_llm = _RoutingFakeLlm(malformed_for_specialist="finops")
    squad = build_parallel_review_squad(model=fake_llm)
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'err_span.db').as_posix()}"
    session_service = create_session_service(ArchGuardSettings(session_db_url=db_url))

    try:
        await session_service.create_session(
            app_name="archguard",
            user_id="user-4",
            session_id="sess-no-spec",
            state={},
        )
        runner = Runner(
            app_name="archguard",
            agent=squad,
            session_service=session_service,
        )
        trigger = types.Content(
            role="user",
            parts=[types.Part.from_text(text="Run.")],
        )
        with pytest.raises(ValueError, match="proposal_spec"):
            async for _ in runner.run_async(
                user_id="user-4",
                session_id="sess-no-spec",
                new_message=trigger,
            ):
                pass

        await session_service.create_session(
            app_name="archguard",
            user_id="user-4",
            session_id="sess-err-span",
            state={
                "proposal_spec": ProposalSpec(
                    title="Payments",
                    summary="Valid summary",
                ).model_dump()
            },
        )
        with pytest.raises(ValidationError):
            async for _ in runner.run_async(
                user_id="user-4",
                session_id="sess-err-span",
                new_message=trigger,
            ):
                pass

        spans = [s for s in exporter.get_finished_spans() if s.name == "archguard.parallel_review"]
        assert len(spans) == 1
        assert spans[0].status.status_code == StatusCode.ERROR
        assert len(spans[0].events) == 0
    finally:
        await session_service.db_engine.dispose()
