"""Deterministic ADK agent orchestration for ArchGuard (INV-1, INV-3, AD-4)."""

from typing import Any

from google.adk.agents import LlmAgent, SequentialAgent

from archguard.callbacks.pii_guardrail import redact_pii_before_model
from archguard.config import ArchGuardSettings, get_settings
from archguard.schemas import ProposalSpec

_INTAKE_INSTRUCTION = (
    "Você é o agente de triagem técnica do ArchGuard. "
    "Analise a proposta técnica fornecida pelo usuário e extraia uma especificação "
    "estruturada no formato ProposalSpec, identificando título, resumo, componentes, "
    "fluxos de dados, requisitos não funcionais, restrições e perguntas em aberto. "
    "Nunca invente informações ausentes; registre lacunas em open_questions."
)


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
