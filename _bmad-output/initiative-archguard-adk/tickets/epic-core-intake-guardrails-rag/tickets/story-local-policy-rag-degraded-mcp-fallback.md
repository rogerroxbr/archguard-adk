---
id: 2
type: story
title: "Local Policy RAG & Degraded MCP Fallback"
parent: "epic-core-intake-guardrails-rag"
covers:
  - E01-REQ-06
  - E01-REQ-07
  - E01-REQ-08
okrs:
  - OKR-2
  - OKR-4
invariants:
  - INV-1
  - INV-3
context:
  - AGENTS.md
  - _bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md
after:
  - 1
refined: true
hitl: false
risk: medium
---

# Local Policy RAG & Degraded MCP Fallback

## Description

Adiciona a recuperação normativa local em `ChromaDB` embutido (`retrieve_policy` e `evaluate_retrieval`) e o fallback *read-only* via `MCPToolset` com degradação graciosa em caso de falha ou timeout, preenchendo `Session.state["policy_context"]` com citações verificáveis.

## Requirements

- **E01-REQ-06 (OKR-2) — Consulta RAG local:** WHEN `intake_and_research_agent` evaluates a `ProposalSpec`, `retrieve_policy` and `evaluate_retrieval` shall query `ChromaDB` and populate `Session.state["policy_context"]`.
- **E01-REQ-07 — Fallback MCP com degradação graciosa:** IF `evaluate_retrieval` marks local context insufficient, THEN `intake_and_research_agent` shall query `MCPToolset` read-only or log a gap on timeout/failure.
- **E01-REQ-08 (OKR-4) — Instrumentação de latência:** WHEN `intake_and_research_agent` finishes a run, OpenTelemetry tracing shall record stage latency without logging unredacted proposal text.

## Invariants & Boundaries

- Binding invariants: `INV-1` (Redação de PII), `INV-3` (Orquestração determinística).
- Must not change: Preserva `redact_pii_before_model`, `ProposalSpec` e `DatabaseSessionService` da História `1.1`.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E01-REQ-06 | `ProposalSpec` coberto por políticas indexadas no `ChromaDB` local | `Session.state["policy_context"]` preenchido com trechos e IDs/seções citáveis sem acionar MCP | `uv run pytest` |
| E01-REQ-07 (fallback ok) | `evaluate_retrieval` retorna suficiência baixa e `MCPToolset` responde | `PolicyContext` inclui fontes externas read-only | `uv run pytest` (com mock MCP) |
| E01-REQ-07 (timeout/erro) | `MCPToolset` falha ou estoura timeout configurado | Pipeline conclui com contexto local e registra lacuna explícita sem inventar norma (`AD-5`) | `uv run pytest` (teste negativo) |
| E01-REQ-08 | Execução completa do intake com RAG/MCP | Span OpenTelemetry registra latência da etapa sem PII | `uv run pytest` |

Verify: `uv run pytest` valida consulta `ChromaDB` local, acionamento condicional de `MCPToolset` e degradação limpa em falha de MCP.

## References

- parent — `_bmad-output/initiative-archguard-adk/tickets/epic-core-intake-guardrails-rag/epic-core-intake-guardrails-rag.md`, section Requirements
- architecture — `_bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md` (AD-5)
- context — `AGENTS.md`
