"""Deterministic ADK agent orchestration for ArchGuard (INV-1, INV-3, AD-4)."""

import logging
import time
from collections.abc import AsyncGenerator
from typing import Any

from google.adk.agents import LlmAgent, LoopAgent, ParallelAgent, SequentialAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.adk.tools import ToolContext
from google.genai import types
from opentelemetry import trace
from opentelemetry.trace import StatusCode

from archguard.callbacks.hitl_gate import require_architect_approval
from archguard.callbacks.pii_guardrail import redact_pii_before_model
from archguard.config import ArchGuardSettings, get_settings
from archguard.logging import log_event
from archguard.schemas import (
    ADRDocument,
    CriticVerdict,
    ProposalSpec,
    SpecialistReview,
    validate_state_model,
)
from archguard.tools import (
    evaluate_retrieval,
    publish_adr_artifact,
    query_mcp_with_fallback,
    retrieve_policy,
)

_TRACER = trace.get_tracer("archguard.agent")
_LOGGER = logging.getLogger(__name__)

_INTAKE_INSTRUCTION = (
    "Você é o agente de triagem técnica e pesquisa normativa do ArchGuard. "
    "1) Analise a proposta técnica fornecida pelo usuário e identifique seus componentes, "
    "fluxos de dados, requisitos não funcionais e restrições. "
    "2) Consulte as políticas internas usando `retrieve_policy` e valide a cobertura "
    "com `evaluate_retrieval`. "
    "3) Somente se `evaluate_retrieval` retornar `sufficient=False`, consulte fontes externas "
    "somente leitura com `query_mcp_with_fallback`. "
    "4) Extraia a especificação estruturada final no formato ProposalSpec. "
    "Nunca invente informações ou normas ausentes; registre lacunas em `open_questions`."
)


def _specialist_instruction(role_title: str, focus: str, specialist_id: str) -> str:
    return (
        f"Você é o revisor especialista de {role_title} do ArchGuard. "
        "Analise a especificação da proposta em `{proposal_spec}` e o contexto normativo "
        f"em `{{policy_context?}}`. Avalie {focus}. "
        f"Produza um SpecialistReview com `specialist='{specialist_id}'`, achados priorizados "
        "de P0 a P3, recomendações acionáveis, `policy_references` aplicáveis e "
        "`open_questions` para lacunas. Nunca invente normas ausentes."
    )


_SPECIALIST_CONFIGS: tuple[dict[str, str], ...] = (
    {
        "name": "architecture_reviewer",
        "tier": "reasoning",
        "output_key": "arch_review",
        "description": "Evaluates system architecture, resilience, coupling, and scalability.",
        "instruction": _specialist_instruction(
            "Arquitetura de Sistemas",
            "acoplamento, escalabilidade, resiliência, fronteiras de serviço, "
            "observabilidade e aderência às políticas internas",
            "architecture",
        ),
    },
    {
        "name": "security_compliance_reviewer",
        "tier": "reasoning",
        "output_key": "sec_review",
        "description": "Evaluates security controls, trust boundaries, and LGPD compliance.",
        "instruction": _specialist_instruction(
            "Segurança e Conformidade (LGPD)",
            "fronteiras de confiança, proteção de PII, criptografia, "
            "autenticação/autorização, trilha de auditoria e conformidade LGPD",
            "security_compliance",
        ),
    },
    {
        "name": "finops_reviewer",
        "tier": "fast",
        "output_key": "finops_review",
        "description": "Evaluates cloud cost efficiency, capacity sizing, and FinOps risks.",
        "instruction": _specialist_instruction(
            "FinOps e Eficiência de Custos",
            "custos de computação, armazenamento, transferência de dados, "
            "chamadas de API/LLM, dimensionamento e riscos financeiros",
            "finops",
        ),
    },
)


def _build_intake_tools(settings: ArchGuardSettings) -> list[Any]:
    """Bind ArchGuardSettings into ADK-compatible tool wrappers without exposing settings."""

    def retrieve_policy_tool(query: str, tool_context: ToolContext | None = None) -> dict[str, Any]:
        """Query embedded ChromaDB for internal policies and update policy_context."""
        return retrieve_policy(query, tool_context=tool_context, settings=settings)

    def evaluate_retrieval_tool(
        tool_context: ToolContext | None = None,
        min_score: float | None = None,
        scores: list[float] | None = None,
    ) -> dict[str, Any]:
        """Evaluate whether local RAG retrieval meets the sufficiency threshold."""
        return evaluate_retrieval(
            tool_context=tool_context,
            min_score=min_score,
            scores=scores,
            settings=settings,
        )

    async def query_mcp_with_fallback_tool(
        query: str,
        tool_context: ToolContext | None = None,
    ) -> dict[str, Any]:
        """Query read-only MCP docs on RAG insufficiency, degrading cleanly on failure."""
        return await query_mcp_with_fallback(
            query,
            tool_context=tool_context,
            settings=settings,
        )

    retrieve_policy_tool.__name__ = "retrieve_policy"
    evaluate_retrieval_tool.__name__ = "evaluate_retrieval"
    query_mcp_with_fallback_tool.__name__ = "query_mcp_with_fallback"
    return [retrieve_policy_tool, evaluate_retrieval_tool, query_mcp_with_fallback_tool]


_ADR_WRITER_INSTRUCTION = (
    "Você é o redator de ADR do ArchGuard. "
    "Consolide a especificação em `{proposal_spec}`, o contexto normativo em `{policy_context?}`, "
    "e os pareceres especialistas em `{arch_review}`, `{sec_review}` e `{finops_review}` em um "
    "`ADRDocument` estruturado e completo, mantendo `status=\"Proposed\"` antes da aprovação HITL. "
    "Se houver feedback anterior do crítico em `{critic_feedback?}`, corrija todos os pontos "
    "apontados antes de finalizar o novo rascunho. "
    "Garanta que TODO risco P0 e P1 possua uma `mitigation` concreta e ao menos uma fonte "
    "recuperada em `sources` (INV-5). Nunca invente normas ausentes; registre lacunas em "
    "`open_questions`."
)

_QUALITY_GATE_CRITIC_INSTRUCTION = (
    "Você é o revisor de portão de qualidade (Quality Gate Critic) do ArchGuard. "
    "Avalie o rascunho em `{adr_draft}` frente ao contexto normativo em `{policy_context?}` "
    "e produza um `CriticVerdict`. "
    "Verifique obrigatoriamente (INV-5) se TODO risco P0 e P1 em `adr_draft.risks` cita uma "
    "`mitigation` concreta e ao menos uma fonte recuperada em `sources`, além da consistência "
    "geral de `context`, `decision`, `consequences` e `policy_references`. "
    "Aprove (`approved=True`) somente quando não houver pendências ou riscos P0/P1 sem "
    "embasamento; caso contrário, defina `approved=False` com `issues`, `ungrounded_risks` e "
    "`revision_instructions` acionáveis."
)


_ADR_PUBLISHER_INSTRUCTION = (
    "Você é o agente publicador de ADR do ArchGuard. "
    "Chame a ferramenta `publish_adr_artifact` para persistir o rascunho em `{adr_draft?}`. "
    "Se a ferramenta bloquear a publicação por falta de aprovação humana (`awaiting_hitl`), "
    "informe claramente que a sessão aguarda aprovação via `POST /sessions/<session_id>/approve`."
)


def _find_ungrounded_p0_p1_risks(adr_draft: ADRDocument) -> list[str]:
    """Return descriptions of P0/P1 risks missing a concrete mitigation or retrieved source."""
    ungrounded: list[str] = []
    for risk in adr_draft.risks:
        if risk.severity not in ("P0", "P1"):
            continue
        missing: list[str] = []
        if not risk.mitigation or not risk.mitigation.strip():
            missing.append("mitigation")
        if not any(isinstance(src, str) and src.strip() for src in risk.sources):
            missing.append("sources")
        if missing:
            ungrounded.append(f"[{risk.severity}] {risk.title}: missing {', '.join(missing)}")
    return ungrounded


def _enforce_critic_grounding_and_escalation(
    callback_context: CallbackContext,
) -> types.Content | None:
    """Deterministically enforce INV-5 on P0/P1 risks before allowing loop escalation."""
    raw_verdict = callback_context.state.get("critic_feedback")
    if raw_verdict is None:
        return None
    verdict = validate_state_model(raw_verdict, CriticVerdict)

    raw_adr = callback_context.state.get("adr_draft")
    if raw_adr is None:
        ungrounded = ["Missing adr_draft in Session.state."]
    else:
        adr_draft = validate_state_model(raw_adr, ADRDocument)
        ungrounded = _find_ungrounded_p0_p1_risks(adr_draft)

    if ungrounded:
        issues = list(verdict.issues)
        for item in ungrounded:
            msg = f"INV-5 violation: {item}"
            if msg not in issues:
                issues.append(msg)
        merged_ungrounded = list(dict.fromkeys([*verdict.ungrounded_risks, *ungrounded]))
        instructions = list(verdict.revision_instructions)
        inv5_instruction = (
            "Provide concrete mitigation and retrieved sources for every P0/P1 risk."
        )
        if inv5_instruction not in instructions:
            instructions.append(inv5_instruction)

        rejected = CriticVerdict(
            approved=False,
            summary=(
                "Rejected by deterministic INV-5 gate: P0/P1 risks lack mitigation or source."
            ),
            issues=issues,
            ungrounded_risks=merged_ungrounded,
            revision_instructions=instructions,
        )
        callback_context.state["critic_feedback"] = rejected.model_dump()
        callback_context.actions.escalate = False
        log_event(
            _LOGGER,
            "adr_synthesis.inv5_rejected",
            level=logging.WARNING,
            ungrounded_count=len(merged_ungrounded),
        )
        return types.Content(
            role="model",
            parts=[types.Part.from_text(text=rejected.model_dump_json())],
        )

    if verdict.approved:
        callback_context.actions.escalate = True
        # Return Content so ADK emits an Event carrying actions.escalate = True.
        return types.Content(
            role="model",
            parts=[types.Part.from_text(text=verdict.model_dump_json())],
        )

    callback_context.actions.escalate = False
    return None


async def _run_traced_stage(
    *,
    ctx: InvocationContext,
    span_name: str,
    stage: str,
    events: AsyncGenerator[Event],
) -> AsyncGenerator[Event]:
    """Yield stage events while recording PII-free OpenTelemetry latency."""
    start_time = time.perf_counter()
    # Use start_span (without contextvars token) so async yields never leak tokens.
    span = _TRACER.start_span(span_name)
    span.set_attribute("archguard.stage", stage)
    session_id = getattr(getattr(ctx, "session", None), "id", None)
    if isinstance(session_id, str) and session_id:
        span.set_attribute("archguard.session_id", session_id)

    failed = False
    try:
        while True:
            # Attach span only while advancing the inner generator so yield never leaks tokens.
            with trace.use_span(
                span,
                end_on_exit=False,
                record_exception=False,
                set_status_on_exception=False,
            ):
                try:
                    event = await events.__anext__()
                except StopAsyncIteration:
                    break
            yield event
    except BaseException:
        failed = True
        span.set_status(StatusCode.ERROR)
        raise
    finally:
        try:
            await events.aclose()
        finally:
            try:
                elapsed_ms = round((time.perf_counter() - start_time) * 1000.0, 3)
                span.set_attribute("archguard.duration_ms", elapsed_ms)
                log_event(
                    _LOGGER,
                    "stage.failed" if failed else "stage.completed",
                    level=logging.ERROR if failed else logging.INFO,
                    session_id=session_id if isinstance(session_id, str) and session_id else None,
                    span=span,
                    stage=stage,
                    duration_ms=elapsed_ms,
                )
            finally:
                span.end()


class _TracedParallelAgent(ParallelAgent):
    """ParallelAgent that records PII-free stage latency via OpenTelemetry."""

    async def _run_async_impl(self, ctx: InvocationContext) -> AsyncGenerator[Event]:
        if "proposal_spec" not in ctx.session.state:
            raise ValueError(
                "Session.state['proposal_spec'] is required before running parallel_review_squad."
            )

        async for event in _run_traced_stage(
            ctx=ctx,
            span_name="archguard.parallel_review",
            stage="parallel_review",
            events=super()._run_async_impl(ctx),
        ):
            yield event


class _TracedLoopAgent(LoopAgent):
    """LoopAgent that records PII-free stage latency via OpenTelemetry."""

    async def _run_async_impl(self, ctx: InvocationContext) -> AsyncGenerator[Event]:
        for required_key in ("proposal_spec", "arch_review", "sec_review", "finops_review"):
            if ctx.session.state.get(required_key) is None:
                raise ValueError(
                    f"Session.state['{required_key}'] is required before running "
                    "adr_synthesis_loop."
                )

        async for event in _run_traced_stage(
            ctx=ctx,
            span_name="archguard.adr_synthesis",
            stage="adr_synthesis",
            events=super()._run_async_impl(ctx),
        ):
            yield event


def _resolve_model(
    *,
    tier: str,
    settings: ArchGuardSettings,
    model: Any | None,
    model_fast: Any | None,
    model_reasoning: Any | None,
) -> Any:
    if model is not None:
        return model
    if tier == "reasoning":
        return model_reasoning if model_reasoning is not None else settings.model_reasoning
    if tier == "fast":
        return model_fast if model_fast is not None else settings.model_fast
    raise ValueError(f"Unsupported capability tier: {tier}")


def build_intake_agent(
    settings: ArchGuardSettings | None = None,
    *,
    model: Any | None = None,
    model_fast: Any | None = None,
) -> LlmAgent:
    """Create the proposal intake LlmAgent with P0 PII redaction and typed output."""
    resolved_settings = settings or get_settings()
    resolved_model = _resolve_model(
        tier="fast",
        settings=resolved_settings,
        model=model,
        model_fast=model_fast,
        model_reasoning=None,
    )

    return LlmAgent(
        name="intake_and_research_agent",
        model=resolved_model,
        description="Extracts a structured ProposalSpec from a redacted technical proposal.",
        instruction=_INTAKE_INSTRUCTION,
        tools=_build_intake_tools(resolved_settings),
        output_schema=ProposalSpec,
        output_key="proposal_spec",
        before_model_callback=redact_pii_before_model,
    )


def build_parallel_review_squad(
    settings: ArchGuardSettings | None = None,
    *,
    model: Any | None = None,
    model_fast: Any | None = None,
    model_reasoning: Any | None = None,
) -> ParallelAgent:
    """Create the parallel specialist review squad with PII redaction and OTel timing."""
    resolved_settings = settings or get_settings()
    specialists = [
        LlmAgent(
            name=cfg["name"],
            model=_resolve_model(
                tier=cfg["tier"],
                settings=resolved_settings,
                model=model,
                model_fast=model_fast,
                model_reasoning=model_reasoning,
            ),
            description=cfg["description"],
            instruction=cfg["instruction"],
            output_schema=SpecialistReview,
            output_key=cfg["output_key"],
            before_model_callback=redact_pii_before_model,
        )
        for cfg in _SPECIALIST_CONFIGS
    ]

    return _TracedParallelAgent(
        name="parallel_review_squad",
        description=(
            "Runs architecture, security/LGPD, and FinOps specialist reviews concurrently."
        ),
        sub_agents=specialists,
    )


def build_adr_synthesis_loop(
    settings: ArchGuardSettings | None = None,
    *,
    model: Any | None = None,
    model_fast: Any | None = None,
    model_reasoning: Any | None = None,
) -> LoopAgent:
    """Create the bounded evaluator-optimizer ADR synthesis LoopAgent (INV-3, INV-4, INV-5)."""
    resolved_settings = settings or get_settings()
    adr_writer = LlmAgent(
        name="adr_writer",
        model=_resolve_model(
            tier="reasoning",
            settings=resolved_settings,
            model=model,
            model_fast=model_fast,
            model_reasoning=model_reasoning,
        ),
        description="Consolidates specialist reviews into a grounded ADRDocument.",
        instruction=_ADR_WRITER_INSTRUCTION,
        output_schema=ADRDocument,
        output_key="adr_draft",
        before_model_callback=redact_pii_before_model,
    )
    quality_gate_critic = LlmAgent(
        name="quality_gate_critic",
        model=_resolve_model(
            tier="fast",
            settings=resolved_settings,
            model=model,
            model_fast=model_fast,
            model_reasoning=model_reasoning,
        ),
        description="Verifies ADRDocument completeness and P0/P1 grounding before escalation.",
        instruction=_QUALITY_GATE_CRITIC_INSTRUCTION,
        output_schema=CriticVerdict,
        output_key="critic_feedback",
        before_model_callback=redact_pii_before_model,
        after_agent_callback=_enforce_critic_grounding_and_escalation,
    )
    return _TracedLoopAgent(
        name="adr_synthesis_loop",
        description="Iteratively drafts and critiques the ADRDocument up to 3 cycles.",
        sub_agents=[adr_writer, quality_gate_critic],
        max_iterations=3,
    )


def build_adr_publisher_agent(
    settings: ArchGuardSettings | None = None,
    *,
    model: Any | None = None,
    model_fast: Any | None = None,
) -> LlmAgent:
    """Create the HITL-gated ADR publisher LlmAgent (INV-1, INV-2)."""
    resolved_settings = settings or get_settings()
    resolved_model = _resolve_model(
        tier="fast",
        settings=resolved_settings,
        model=model,
        model_fast=model_fast,
        model_reasoning=None,
    )
    return LlmAgent(
        name="adr_publisher",
        model=resolved_model,
        description="Publishes the approved ADRDocument as a versioned artifact after HITL.",
        instruction=_ADR_PUBLISHER_INSTRUCTION,
        tools=[publish_adr_artifact],
        before_model_callback=redact_pii_before_model,
        before_tool_callback=require_architect_approval,
    )


def build_root_agent(
    settings: ArchGuardSettings | None = None,
    *,
    model: Any | None = None,
    model_fast: Any | None = None,
    model_reasoning: Any | None = None,
) -> SequentialAgent:
    """Create the deterministic SequentialAgent orchestrator."""
    resolved_settings = settings or get_settings()
    intake_agent = build_intake_agent(
        settings=resolved_settings,
        model=model,
        model_fast=model_fast,
    )
    review_squad = build_parallel_review_squad(
        settings=resolved_settings,
        model=model,
        model_fast=model_fast,
        model_reasoning=model_reasoning,
    )
    adr_loop = build_adr_synthesis_loop(
        settings=resolved_settings,
        model=model,
        model_fast=model_fast,
        model_reasoning=model_reasoning,
    )
    adr_publisher = build_adr_publisher_agent(
        settings=resolved_settings,
        model=model,
        model_fast=model_fast,
    )
    return SequentialAgent(
        name="archguard_orchestrator",
        description="Deterministic orchestrator for ArchGuard proposal auditing.",
        sub_agents=[intake_agent, review_squad, adr_loop, adr_publisher],
    )


root_agent = build_root_agent()
intake_and_research_agent = root_agent.sub_agents[0]
parallel_review_squad = root_agent.sub_agents[1]
adr_synthesis_loop = root_agent.sub_agents[2]
adr_publisher = root_agent.sub_agents[3]
