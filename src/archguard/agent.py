"""Deterministic ADK agent orchestration for ArchGuard (INV-1, INV-3, AD-4)."""

import time
from collections.abc import AsyncGenerator
from typing import Any

from google.adk.agents import LlmAgent, ParallelAgent, SequentialAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.adk.tools import ToolContext
from opentelemetry import trace

from archguard.callbacks.pii_guardrail import redact_pii_before_model
from archguard.config import ArchGuardSettings, get_settings
from archguard.schemas import ProposalSpec, SpecialistReview
from archguard.tools import (
    evaluate_retrieval,
    query_mcp_with_fallback,
    retrieve_policy,
)

_TRACER = trace.get_tracer("archguard.agent")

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

_SPECIALIST_CONFIGS: tuple[dict[str, str], ...] = (
    {
        "name": "architecture_reviewer",
        "tier": "reasoning",
        "output_key": "arch_review",
        "description": "Evaluates system architecture, resilience, coupling, and scalability.",
        "instruction": (
            "Você é o revisor especialista de Arquitetura de Sistemas do ArchGuard. "
            "Analise a especificação da proposta em `{proposal_spec}` e o contexto normativo "
            "em `{policy_context?}`. Avalie acoplamento, escalabilidade, resiliência, "
            "fronteiras de serviço, observabilidade e aderência às políticas internas. "
            "Produza um SpecialistReview com `specialist='architecture'`, achados priorizados "
            "de P0 a P3, recomendações acionáveis, `policy_references` aplicáveis e "
            "`open_questions` para lacunas. Nunca invente normas ausentes."
        ),
    },
    {
        "name": "security_compliance_reviewer",
        "tier": "reasoning",
        "output_key": "sec_review",
        "description": "Evaluates security controls, trust boundaries, and LGPD compliance.",
        "instruction": (
            "Você é o revisor especialista de Segurança e Conformidade (LGPD) do ArchGuard. "
            "Analise a especificação da proposta em `{proposal_spec}` e o contexto normativo "
            "em `{policy_context?}`. Avalie fronteiras de confiança, proteção de PII, "
            "criptografia, autenticação/autorização, trilha de auditoria e conformidade LGPD. "
            "Produza um SpecialistReview com `specialist='security_compliance'`, achados "
            "priorizados de P0 a P3, recomendações acionáveis, `policy_references` aplicáveis "
            "e `open_questions` para lacunas. Nunca invente normas ausentes."
        ),
    },
    {
        "name": "finops_reviewer",
        "tier": "fast",
        "output_key": "finops_review",
        "description": "Evaluates cloud cost efficiency, capacity sizing, and FinOps risks.",
        "instruction": (
            "Você é o revisor especialista de FinOps e Eficiência de Custos do ArchGuard. "
            "Analise a especificação da proposta em `{proposal_spec}` e o contexto normativo "
            "em `{policy_context?}`. Avalie custos de computação, armazenamento, transferência "
            "de dados, chamadas de API/LLM, dimensionamento e riscos financeiros. "
            "Produza um SpecialistReview com `specialist='finops'`, achados priorizados "
            "de P0 a P3, recomendações acionáveis, `policy_references` aplicáveis e "
            "`open_questions` para lacunas. Nunca invente normas ausentes."
        ),
    },
)


def _build_intake_tools(settings: ArchGuardSettings) -> list[Any]:
    """Bind ArchGuardSettings into ADK-compatible tool wrappers without exposing settings."""

    def retrieve_policy_tool(query: str, tool_context: ToolContext | None = None) -> dict[str, Any]:
        """Query embedded ChromaDB for internal policies and update Session.state."""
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
        return await query_mcp_with_fallback(query, tool_context=tool_context, settings=settings)

    retrieve_policy_tool.__name__ = "retrieve_policy"
    evaluate_retrieval_tool.__name__ = "evaluate_retrieval"
    query_mcp_with_fallback_tool.__name__ = "query_mcp_with_fallback"
    return [retrieve_policy_tool, evaluate_retrieval_tool, query_mcp_with_fallback_tool]


class _TracedParallelAgent(ParallelAgent):
    """ParallelAgent that records an OTel stage span without PII or exception events."""

    async def _run_async_impl(self, ctx: InvocationContext) -> AsyncGenerator[Event]:
        start_time = time.perf_counter()
        with _TRACER.start_as_current_span(
            "archguard.parallel_review",
            record_exception=False,
        ) as span:
            span.set_attribute("archguard.stage", "parallel_review")
            session_id = getattr(getattr(ctx, "session", None), "id", None)
            if isinstance(session_id, str) and session_id:
                span.set_attribute("archguard.session_id", session_id)
            try:
                async for event in super()._run_async_impl(ctx):
                    yield event
            finally:
                elapsed_ms = (time.perf_counter() - start_time) * 1000.0
                span.set_attribute("archguard.duration_ms", round(elapsed_ms, 3))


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
    return model_fast if model_fast is not None else settings.model_fast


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
    return SequentialAgent(
        name="archguard_orchestrator",
        description="Deterministic orchestrator for ArchGuard proposal auditing.",
        sub_agents=[intake_agent, review_squad],
    )


intake_and_research_agent = build_intake_agent()
parallel_review_squad = build_parallel_review_squad()
root_agent = SequentialAgent(
    name="archguard_orchestrator",
    description="Deterministic orchestrator for ArchGuard proposal auditing.",
    sub_agents=[intake_and_research_agent, parallel_review_squad],
)
