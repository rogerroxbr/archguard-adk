"""Unit and integration tests for Story 2.2 evaluator-optimizer ADR synthesis loop."""

from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Literal

import pytest
from google.adk.agents import LlmAgent, LoopAgent, SequentialAgent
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
    adr_synthesis_loop,
    build_adr_synthesis_loop,
    root_agent,
)
from archguard.callbacks.pii_guardrail import redact_pii_before_model
from archguard.config import ArchGuardSettings
from archguard.runner import create_session_service
from archguard.schemas import (
    ADRDocument,
    ADRRisk,
    CriticVerdict,
    PolicyContext,
    ProposalSpec,
    ReviewFinding,
    SpecialistReview,
)


def _make_base_state(*, include_policy_context: bool = True) -> dict[str, object]:
    spec = ProposalSpec(
        title="Event-Driven Payments Gateway",
        summary=(
            "Async queue intake for payments. Contact lead@corp-example.com "
            "CPF 123.456.789-01 token Bearer secret_token_xyz."
        ),
        components=["api-gateway", "payments-worker", "outbox-db"],
        data_flows=["client -> api-gateway -> queue -> payments-worker"],
        non_functional_requirements=["p99 <= 250ms"],
        constraints=["LGPD compliance"],
    )
    arch = SpecialistReview(
        specialist="architecture",
        summary="Outbox pattern required for delivery guarantees.",
        findings=[
            ReviewFinding(
                severity="P1",
                title="Consumer idempotency",
                description="Duplicate events may cause double charges.",
                recommendation="Enforce idempotency key per transaction.",
                policy_references=["POL-ARCH-01"],
            )
        ],
        policy_references=["POL-ARCH-01"],
    )
    sec = SpecialistReview(
        specialist="security_compliance",
        summary="PII and credentials must be encrypted and masked.",
        findings=[
            ReviewFinding(
                severity="P0",
                title="Payload PII exposure",
                description="Payment events carry sensitive customer identifiers.",
                recommendation="Tokenize PAN/CPF before publishing to broker.",
                policy_references=["POL-SEC-LGPD-02"],
            )
        ],
        policy_references=["POL-SEC-LGPD-02"],
    )
    finops = SpecialistReview(
        specialist="finops",
        summary="Worker autoscaling should cap concurrency.",
        findings=[
            ReviewFinding(
                severity="P2",
                title="Unbounded DLQ retention",
                description="Long retention increases storage cost.",
                recommendation="Set 14-day TTL on DLQ messages.",
                policy_references=["POL-FIN-03"],
            )
        ],
        policy_references=["POL-FIN-03"],
    )
    state: dict[str, object] = {
        "proposal_spec": spec.model_dump(),
        "arch_review": arch.model_dump(),
        "sec_review": sec.model_dump(),
        "finops_review": finops.model_dump(),
    }
    if include_policy_context:
        state["policy_context"] = PolicyContext(
            matched_policies=[
                "POL-ARCH-01: Use idempotent consumers for async workflows.",
                "POL-SEC-LGPD-02: Tokenize PII before event emission.",
            ],
            sources=["POL-ARCH-01", "POL-SEC-LGPD-02", "POL-FIN-03"],
        ).model_dump()
    return state


def _grounded_adr() -> ADRDocument:
    return ADRDocument(
        title="ADR-001: Event-Driven Payments Gateway",
        status="Proposed",
        context="Async payment processing requires reliability and LGPD compliance.",
        decision="Adopt transactional outbox with tokenized payloads and idempotent consumers.",
        consequences=["At-least-once delivery with deduplication.", "Zero raw PII in broker."],
        alternatives_considered=["Synchronous REST orchestration (rejected due to coupling)."],
        risks=[
            ADRRisk(
                severity="P0",
                title="Payload PII exposure",
                description="Raw customer identifiers in broker topics violate LGPD.",
                mitigation="Tokenize CPF and payment identifiers prior to outbox write.",
                sources=["POL-SEC-LGPD-02"],
            ),
            ADRRisk(
                severity="P1",
                title="Consumer idempotency",
                description="Retries could trigger duplicate payment settlement.",
                mitigation="Persist unique transaction idempotency keys in outbox-db.",
                sources=["POL-ARCH-01"],
            ),
        ],
        policy_references=["POL-ARCH-01", "POL-SEC-LGPD-02", "POL-FIN-03"],
        open_questions=[],
    )


class _LoopFakeLlm(BaseLlm):
    """Fake BaseLlm driving adr_writer and quality_gate_critic across loop scenarios."""

    model: str = "fake-loop-llm"
    mode: Literal["approve_immediately", "fix_on_second_cycle", "always_reject", "malformed_adr"]
    captured_requests: list[LlmRequest] = Field(default_factory=list)
    writer_calls: int = 0
    critic_calls: int = 0

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse]:
        del stream
        self.captured_requests.append(llm_request)
        sys_instruction = str(getattr(llm_request.config, "system_instruction", "") or "")

        if "redator de ADR" in sys_instruction:
            self.writer_calls += 1
            if self.mode == "malformed_adr":
                text = '{"invalid": "missing ADRDocument required fields"}'
            elif self.mode == "fix_on_second_cycle" and self.writer_calls == 1:
                ungrounded = ADRDocument(
                    title="ADR-001: Event-Driven Payments Gateway",
                    context="Async payment processing.",
                    decision="Adopt transactional outbox.",
                    risks=[
                        ADRRisk(
                            severity="P0",
                            title="Payload PII exposure",
                            description="Raw customer identifiers in broker topics.",
                            mitigation="",
                            sources=[],
                        )
                    ],
                )
                text = ungrounded.model_dump_json()
            else:
                text = _grounded_adr().model_dump_json()
        elif "Quality Gate Critic" in sys_instruction:
            self.critic_calls += 1
            if self.mode == "always_reject":
                verdict = CriticVerdict(
                    approved=False,
                    summary="Decision section still lacks rollback details.",
                    issues=["Missing explicit rollback strategy for outbox migration."],
                    revision_instructions=["Add rollback strategy to decision and consequences."],
                )
            else:
                # Even in fix_on_second_cycle cycle 1, return approved=True to prove the
                # deterministic INV-5 gate blocks escalation when P0/P1 lacks mitigation/source.
                verdict = CriticVerdict(
                    approved=True,
                    summary="ADR meets quality and grounding criteria.",
                )
            text = verdict.model_dump_json()
        else:
            raise AssertionError(f"Unexpected system instruction: {sys_instruction}")

        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part.from_text(text=text)],
            )
        )


def test_adr_document_and_critic_verdict_validation() -> None:
    adr = _grounded_adr()
    assert adr.status == "Proposed"
    assert len(adr.risks) == 2

    verdict = CriticVerdict(approved=True, summary="Grounded and complete.")
    assert verdict.approved is True

    with pytest.raises(ValidationError):
        ADRDocument(title="   ", context="Valid context", decision="Valid decision")

    with pytest.raises(ValidationError):
        ADRDocument(
            title="Valid",
            status="Unknown",  # type: ignore[arg-type]
            context="Valid",
            decision="Valid",
        )

    with pytest.raises(ValidationError):
        ADRRisk(severity="P4", title="Bad", description="Bad")  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        CriticVerdict(approved=False, summary="   ")


def test_adr_synthesis_loop_structure_guardrails_and_tier_routing() -> None:
    assert isinstance(root_agent, SequentialAgent)
    assert root_agent.sub_agents[2].name == "adr_synthesis_loop"
    assert isinstance(adr_synthesis_loop, LoopAgent)
    assert adr_synthesis_loop.max_iterations == 3

    sub_agents = {a.name: a for a in adr_synthesis_loop.sub_agents}
    assert list(sub_agents.keys()) == ["adr_writer", "quality_gate_critic"]

    writer = sub_agents["adr_writer"]
    critic = sub_agents["quality_gate_critic"]
    assert isinstance(writer, LlmAgent)
    assert isinstance(critic, LlmAgent)
    assert writer.before_model_callback is redact_pii_before_model
    assert critic.before_model_callback is redact_pii_before_model
    assert writer.output_schema is ADRDocument
    assert writer.output_key == "adr_draft"
    assert critic.output_schema is CriticVerdict
    assert critic.output_key == "critic_feedback"

    custom_settings = ArchGuardSettings(
        model_fast="gemini-2.5-flash-custom",
        model_reasoning="gemini-2.5-pro-custom",
    )
    custom_loop = build_adr_synthesis_loop(settings=custom_settings)
    assert custom_loop.max_iterations == 3
    assert custom_loop.sub_agents[0].model == "gemini-2.5-pro-custom"
    assert custom_loop.sub_agents[1].model == "gemini-2.5-flash-custom"


async def test_adr_synthesis_loop_approves_grounded_adr_redacts_pii_and_traces_otel(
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

    fake_llm = _LoopFakeLlm(mode="approve_immediately")
    loop = build_adr_synthesis_loop(model=fake_llm)
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'adr_approve.db').as_posix()}"
    session_service = create_session_service(ArchGuardSettings(session_db_url=db_url))

    try:
        # Omit policy_context to verify {policy_context?} and {critic_feedback?} placeholders.
        await session_service.create_session(
            app_name="archguard",
            user_id="user-1",
            session_id="sess-adr-approve",
            state=_make_base_state(include_policy_context=False),
        )
        runner = Runner(app_name="archguard", agent=loop, session_service=session_service)
        trigger = types.Content(role="user", parts=[types.Part.from_text(text="Synthesize ADR.")])

        escalated_events = []
        async for event in runner.run_async(
            user_id="user-1",
            session_id="sess-adr-approve",
            new_message=trigger,
        ):
            if event.actions.escalate:
                escalated_events.append(event)

        assert len(escalated_events) == 1
        assert fake_llm.writer_calls == 1
        assert fake_llm.critic_calls == 1

        session = await session_service.get_session(
            app_name="archguard",
            user_id="user-1",
            session_id="sess-adr-approve",
        )
        assert session is not None
        adr = ADRDocument.model_validate(session.state["adr_draft"])
        verdict = CriticVerdict.model_validate(session.state["critic_feedback"])
        assert adr.title == "ADR-001: Event-Driven Payments Gateway"
        assert verdict.approved is True

        for req in fake_llm.captured_requests:
            sys_instruction = str(getattr(req.config, "system_instruction", "") or "")
            sent_contents = " ".join(
                part.text
                for content in (req.contents or [])
                for part in (content.parts or [])
                if getattr(part, "text", None)
            )
            for combined in (sys_instruction, sent_contents):
                assert "123.456.789-01" not in combined
                assert "lead@corp-example.com" not in combined
                assert "secret_token_xyz" not in combined

        spans = [s for s in exporter.get_finished_spans() if s.name == "archguard.adr_synthesis"]
        assert len(spans) == 1
        span = spans[0]
        assert span.attributes is not None
        assert span.attributes["archguard.stage"] == "adr_synthesis"
        assert span.attributes["archguard.session_id"] == "sess-adr-approve"
        assert isinstance(span.attributes["archguard.duration_ms"], float)
        assert span.attributes["archguard.duration_ms"] >= 0.0
        assert len(span.events) == 0
        serialized_attrs = str(dict(span.attributes))
        assert "123.456.789-01" not in serialized_attrs
        assert "lead@corp-example.com" not in serialized_attrs
    finally:
        await session_service.db_engine.dispose()


async def test_inv5_gate_blocks_escalation_until_p0_p1_risks_are_grounded(
    tmp_path: Path,
) -> None:
    fake_llm = _LoopFakeLlm(mode="fix_on_second_cycle")
    loop = build_adr_synthesis_loop(model=fake_llm)
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'adr_inv5.db').as_posix()}"
    session_service = create_session_service(ArchGuardSettings(session_db_url=db_url))

    try:
        await session_service.create_session(
            app_name="archguard",
            user_id="user-2",
            session_id="sess-adr-inv5",
            state=_make_base_state(),
        )
        runner = Runner(app_name="archguard", agent=loop, session_service=session_service)
        trigger = types.Content(role="user", parts=[types.Part.from_text(text="Synthesize ADR.")])

        async for _ in runner.run_async(
            user_id="user-2",
            session_id="sess-adr-inv5",
            new_message=trigger,
        ):
            pass

        # Cycle 1 returned ungrounded P0; deterministic INV-5 gate blocked escalation despite
        # critic LLM returning approved=True. Cycle 2 fixed grounding and escalated.
        assert fake_llm.writer_calls == 2
        assert fake_llm.critic_calls == 2

        # Verify cycle-1 INV-5 gate overwrote critic_feedback in Session.state and passed it to
        # adr_writer on cycle 2 (captured_requests[2]).
        cycle2_writer_sys = str(
            getattr(fake_llm.captured_requests[2].config, "system_instruction", "") or ""
        )
        assert "INV-5 violation" in cycle2_writer_sys
        assert "Provide concrete mitigation and retrieved sources" in cycle2_writer_sys
        assert "'approved': False" in cycle2_writer_sys

        session = await session_service.get_session(
            app_name="archguard",
            user_id="user-2",
            session_id="sess-adr-inv5",
        )
        assert session is not None
        verdict = CriticVerdict.model_validate(session.state["critic_feedback"])
        assert verdict.approved is True
        adr = ADRDocument.model_validate(session.state["adr_draft"])
        assert all(r.mitigation and r.sources for r in adr.risks if r.severity in ("P0", "P1"))
    finally:
        await session_service.db_engine.dispose()


async def test_adr_synthesis_loop_terminates_at_max_iterations_on_repeated_rejection(
    tmp_path: Path,
) -> None:
    fake_llm = _LoopFakeLlm(mode="always_reject")
    loop = build_adr_synthesis_loop(model=fake_llm)
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'adr_cap.db').as_posix()}"
    session_service = create_session_service(ArchGuardSettings(session_db_url=db_url))

    try:
        await session_service.create_session(
            app_name="archguard",
            user_id="user-3",
            session_id="sess-adr-cap",
            state=_make_base_state(),
        )
        runner = Runner(app_name="archguard", agent=loop, session_service=session_service)
        trigger = types.Content(role="user", parts=[types.Part.from_text(text="Synthesize ADR.")])

        async for _ in runner.run_async(
            user_id="user-3",
            session_id="sess-adr-cap",
            new_message=trigger,
        ):
            pass

        assert fake_llm.writer_calls == 3
        assert fake_llm.critic_calls == 3

        session = await session_service.get_session(
            app_name="archguard",
            user_id="user-3",
            session_id="sess-adr-cap",
        )
        assert session is not None
        ADRDocument.model_validate(session.state["adr_draft"])
        verdict = CriticVerdict.model_validate(session.state["critic_feedback"])
        assert verdict.approved is False
        assert "Missing explicit rollback strategy" in verdict.issues[0]
    finally:
        await session_service.db_engine.dispose()


async def test_adr_synthesis_loop_requires_reviews_and_marks_error_span_on_failure(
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

    fake_llm = _LoopFakeLlm(mode="malformed_adr")
    loop = build_adr_synthesis_loop(model=fake_llm)
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'adr_err.db').as_posix()}"
    session_service = create_session_service(ArchGuardSettings(session_db_url=db_url))

    try:
        await session_service.create_session(
            app_name="archguard",
            user_id="user-4",
            session_id="sess-missing-reviews",
            state={},
        )
        runner = Runner(app_name="archguard", agent=loop, session_service=session_service)
        trigger = types.Content(role="user", parts=[types.Part.from_text(text="Synthesize ADR.")])

        with pytest.raises(ValueError, match="proposal_spec"):
            async for _ in runner.run_async(
                user_id="user-4",
                session_id="sess-missing-reviews",
                new_message=trigger,
            ):
                pass

        await session_service.create_session(
            app_name="archguard",
            user_id="user-4",
            session_id="sess-malformed-adr",
            state=_make_base_state(),
        )
        with pytest.raises(ValidationError):
            async for _ in runner.run_async(
                user_id="user-4",
                session_id="sess-malformed-adr",
                new_message=trigger,
            ):
                pass

        spans = [s for s in exporter.get_finished_spans() if s.name == "archguard.adr_synthesis"]
        assert len(spans) == 1
        assert spans[0].status.status_code == StatusCode.ERROR
        assert isinstance(spans[0].attributes["archguard.duration_ms"], float)
        assert len(spans[0].events) == 0
    finally:
        await session_service.db_engine.dispose()


def _make_callback_context(state: dict[str, object]) -> object:
    from types import SimpleNamespace

    return SimpleNamespace(state=state, actions=SimpleNamespace(escalate=False))


def test_enforce_critic_grounding_edge_cases_and_json_string_state() -> None:
    gate = agent_module._enforce_critic_grounding_and_escalation

    # P1 missing mitigation alone -> rejected
    p1_no_mitigation = ADRDocument(
        title="ADR",
        context="Context",
        decision="Decision",
        risks=[
            ADRRisk(
                severity="P1",
                title="No mitigation",
                description="Desc",
                mitigation="   ",
                sources=["POL-01"],
            )
        ],
    )
    ctx = _make_callback_context(
        {
            "adr_draft": p1_no_mitigation.model_dump(),
            "critic_feedback": CriticVerdict(approved=True, summary="ok").model_dump(),
        }
    )
    result = gate(ctx)  # type: ignore[arg-type]
    assert result is not None
    assert ctx.actions.escalate is False  # type: ignore[attr-defined]
    assert ctx.state["critic_feedback"]["approved"] is False  # type: ignore[index]
    assert "missing mitigation" in ctx.state["critic_feedback"]["ungrounded_risks"][0]  # type: ignore[index]

    # P1 missing sources alone -> rejected
    p1_no_sources = ADRDocument(
        title="ADR",
        context="Context",
        decision="Decision",
        risks=[
            ADRRisk(
                severity="P1",
                title="No sources",
                description="Desc",
                mitigation="Retry queue",
                sources=["   "],
            )
        ],
    )
    ctx = _make_callback_context(
        {
            "adr_draft": p1_no_sources.model_dump(),
            "critic_feedback": CriticVerdict(
                approved=False,
                summary="Needs work",
                issues=["Clarity"],
                revision_instructions=[
                    "Provide concrete mitigation and retrieved sources for every P0/P1 risk."
                ],
            ).model_dump(),
        }
    )
    gate(ctx)  # type: ignore[arg-type]
    feedback = ctx.state["critic_feedback"]  # type: ignore[index]
    assert "Clarity" in feedback["issues"]
    assert len(feedback["revision_instructions"]) == 1

    # Missing adr_draft -> rejected
    ctx = _make_callback_context(
        {"critic_feedback": CriticVerdict(approved=True, summary="ok").model_dump()}
    )
    gate(ctx)  # type: ignore[arg-type]
    assert ctx.actions.escalate is False  # type: ignore[attr-defined]
    assert "Missing adr_draft in Session.state." in ctx.state["critic_feedback"]["ungrounded_risks"]  # type: ignore[index]

    # P2/P3 without mitigation/sources + JSON string state payloads -> approved & escalates
    p2_only = ADRDocument(
        title="ADR",
        context="Context",
        decision="Decision",
        risks=[ADRRisk(severity="P2", title="Minor", description="Desc")],
    )
    ctx = _make_callback_context(
        {
            "adr_draft": p2_only.model_dump_json(),
            "critic_feedback": CriticVerdict(approved=True, summary="ok").model_dump_json(),
        }
    )
    assert gate(ctx) is not None  # type: ignore[arg-type]
    assert ctx.actions.escalate is True  # type: ignore[attr-defined]


async def test_run_traced_stage_records_error_and_closes_generator_on_cancellation(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import asyncio
    import json
    import logging
    from types import SimpleNamespace

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(
        agent_module,
        "_TRACER",
        trace.get_tracer("archguard.agent", tracer_provider=provider),
    )

    closed = False

    async def _cancellable_events() -> AsyncGenerator[object]:
        nonlocal closed
        try:
            yield "first"
            raise asyncio.CancelledError()
        finally:
            closed = True

    ctx = SimpleNamespace(session=SimpleNamespace(id="sess-cancel"))
    with caplog.at_level(logging.ERROR, logger="archguard.agent"):
        with pytest.raises(asyncio.CancelledError):
            async for _ in agent_module._run_traced_stage(
                ctx=ctx,  # type: ignore[arg-type]
                span_name="archguard.adr_synthesis",
                stage="adr_synthesis",
                events=_cancellable_events(),  # type: ignore[arg-type]
            ):
                pass

    assert closed is True
    spans = [s for s in exporter.get_finished_spans() if s.name == "archguard.adr_synthesis"]
    assert len(spans) == 1
    assert spans[0].status.status_code == StatusCode.ERROR
    assert isinstance(spans[0].attributes["archguard.duration_ms"], float)
    error_logs = [json.loads(r.message) for r in caplog.records if r.levelno == logging.ERROR]
    assert len(error_logs) == 1
    assert error_logs[0]["event"] == "stage.failed"
    assert error_logs[0]["trace_id"] == format(spans[0].context.trace_id, "032x")
    assert error_logs[0]["span_id"] == format(spans[0].context.span_id, "016x")
