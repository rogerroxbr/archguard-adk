"""Deterministic ADK agent orchestration for ArchGuard (INV-1, INV-3, AD-4)."""

from typing import Any

from google.adk.agents import LlmAgent, SequentialAgent
from google.adk.tools import ToolContext

from archguard.callbacks.pii_guardrail import redact_pii_before_model
from archguard.config import ArchGuardSettings, get_settings
from archguard.schemas import ProposalSpec
from archguard.tools import (
    evaluate_retrieval,
    query_mcp_with_fallback,
    retrieve_policy,
)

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


def build_intake_agent(
    settings: ArchGuardSettings | None = None,
    *,
    model: Any | None = None,
) -> LlmAgent:
    """Create the proposal intake LlmAgent with P0 PII redaction and typed output."""
    resolved_settings = settings or get_settings()

    return LlmAgent(
        name="intake_and_research_agent",
        model=model if model is not None else resolved_settings.model_fast,
        description="Extracts a structured ProposalSpec from a redacted technical proposal.",
        instruction=_INTAKE_INSTRUCTION,
        tools=_build_intake_tools(resolved_settings),
        output_schema=ProposalSpec,
        output_key="proposal_spec",
        before_model_callback=redact_pii_before_model,
    )


def build_root_agent(
    settings: ArchGuardSettings | None = None,
    *,
    model: Any | None = None,
) -> SequentialAgent:
    """Create the deterministic SequentialAgent orchestrator."""
    intake_agent = build_intake_agent(settings=settings, model=model)
    return SequentialAgent(
        name="archguard_orchestrator",
        description="Deterministic orchestrator for ArchGuard proposal auditing.",
        sub_agents=[intake_agent],
    )


intake_and_research_agent = build_intake_agent()
root_agent = SequentialAgent(
    name="archguard_orchestrator",
    description="Deterministic orchestrator for ArchGuard proposal auditing.",
    sub_agents=[intake_and_research_agent],
)
