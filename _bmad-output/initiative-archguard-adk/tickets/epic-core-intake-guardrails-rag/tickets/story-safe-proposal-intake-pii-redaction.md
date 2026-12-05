---
id: 1
type: story
title: "Safe Proposal Intake & PII Redaction"
parent: "epic-core-intake-guardrails-rag"
covers:
  - E01-REQ-01
  - E01-REQ-02
  - E01-REQ-03
  - E01-REQ-04
  - E01-REQ-05
  - E01-REQ-08
okrs:
  - OKR-3
  - OKR-4
invariants:
  - INV-1
  - INV-3
context:
  - AGENTS.md
  - _bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md
after: []
refined: true
hitl: false
risk: high
---

# Safe Proposal Intake & PII Redaction

## Description

Inicializa a estrutura Python do projeto (`pyproject.toml` via `uv`, `ArchGuardSettings`, `DatabaseSessionService` em SQLite e schemas Pydantic), garante redação de PII antes de qualquer chamada ao LLM e executa o `intake_and_research_agent` para estruturar propostas Markdown/PDF em `Session.state["proposal_spec"]`.

## Requirements

- **E01-REQ-01 (OKR-3) — Redação de PII pré-modelo:** `redact_pii_before_model` shall mask CPFs, API keys, Bearer tokens, and corporate emails before any `LlmAgent` request.
- **E01-REQ-02 — Extração estruturada da proposta:** WHEN `intake_and_research_agent` receives Markdown or extracted PDF text, `intake_and_research_agent` shall write a validated `ProposalSpec` to `Session.state["proposal_spec"]`.
- **E01-REQ-03 — Rejeição de entrada vazia ou inválida:** IF the input proposal text is empty or unparseable, THEN `intake_and_research_agent` shall return a validation error without calling the LLM.
- **E01-REQ-04 — Configuração via ambiente:** `ArchGuardSettings` shall resolve model IDs and runtime settings from environment variables.
- **E01-REQ-05 — Persistência de sessão:** `DatabaseSessionService` shall persist `Session.state` in SQLite for resumable audits.
- **E01-REQ-08 (OKR-4) — Instrumentação de latência:** WHEN `intake_and_research_agent` finishes a run, OpenTelemetry tracing shall record stage latency without logging unredacted proposal text.

## Invariants & Boundaries

- Binding invariants: `INV-1` (Redação de PII), `INV-3` (Orquestração determinística).
- Must not change: Não implementa ainda recuperação RAG/MCP (`Story 1.2`), revisores paralelos (`E02`) ou endpoint FastAPI (`E03`).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E01-REQ-01 | Proposta sintética contendo CPF, API key, Bearer token e e-mail corporativo | Todos os padrões mascarados antes do payload chegar ao modelo (`0` vazamentos) | `uv run pytest` (teste unitário P0 em `redact_pii_before_model`) |
| E01-REQ-02 | Proposta Markdown/PDF válida via ADK `Runner` | `Session.state["proposal_spec"]` validado contra `ProposalSpec` | `uv run pytest` (teste de integração com runner/mock) |
| E01-REQ-03 | String vazia ou apenas espaços | Erro de validação retornado sem invocar o modelo | `uv run pytest` (teste negativo) |
| E01-REQ-04 / E01-REQ-05 | `ArchGuardSettings` com env vars e `DatabaseSessionService` em SQLite | Sessão salva e recarregada pelo `session_id` com `proposal_spec` intacto | `uv run pytest` |
| E01-REQ-08 | Execução do `intake_and_research_agent` com tracing ativo | Span OpenTelemetry registra duração da etapa sem PII bruto nos atributos | `uv run pytest` |

Verify: `uv run ruff check .` e `uv run pytest` passam com 100% de bloqueio de PII sintético em `redact_pii_before_model` e `ProposalSpec` persistido em SQLite.

## References

- parent — `_bmad-output/initiative-archguard-adk/tickets/epic-core-intake-guardrails-rag/epic-core-intake-guardrails-rag.md`, section Requirements
- architecture — `_bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md` (AD-2, AD-3, AD-4)
- context — `AGENTS.md`
