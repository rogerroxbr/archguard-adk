---
type: epic
title: "Core Intake, Guardrails & RAG"
parent: "initiative-archguard-adk"
covers:
  - CAP-1
okrs:
  - OKR-2
  - OKR-3
  - OKR-4
invariants:
  - INV-1
  - INV-3
sources:
  - _bmad-output/initiative-archguard-adk/initiative-archguard-adk.md
companions:
  - _bmad-output/initiative-archguard-adk/prd-archguard-adk/prd-archguard-adk.md
  - _bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md
after: []
status: done
refined: true
risk: medium
---

# Core Intake, Guardrails & RAG

## Description

Implementa os modelos Pydantic compartilhados, a base de sessão (`DatabaseSessionService`), o callback de redação de PII (`redact_pii_before_model`) e o `intake_and_research_agent` com consulta local em `ChromaDB` e fallback *read-only* via `MCPToolset` (`AD-2`, `AD-3`, `AD-4`, `AD-5`).

## Outcome

Propostas em Markdown ou PDF entram no `intake_and_research_agent` com PII mascarado antes do modelo e produzem `proposal_spec` (`ProposalSpec`) e `policy_context` (`PolicyContext`) tipados no `Session.state`.

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-2 | % de citações de normas internas verificáveis | N/A | 95% | 100% | 100% com seção exata | `adk eval` (`tool_trajectory_avg_score >= 0.90`) | 2 |
| OKR-3 | Ocorrências de PII/segredos enviados sem redação ao LLM | Manual | 0 | 0 | 0 | Testes unitários P0 no `before_model_callback` | 1 |
| OKR-4 | Tempo médio para gerar `adr_draft` a partir da proposta | Dias | <= 90 s | <= 45 s | <= 25 s | Tracing OpenTelemetry / Runner ADK | 1, 2 |

## Invariants

- **INV-1 — Redação de PII:** `redact_pii_before_model` shall redact CPFs, API keys, Bearer tokens, and corporate emails before sending any prompt to an `LlmAgent`.
- **INV-3 — Orquestração determinística:** `archguard_orchestrator` shall execute macro stages via `SequentialAgent`, `ParallelAgent`, and `LoopAgent` instead of free LLM routing.

## Requirements

- **E01-REQ-01 — Redação de PII pré-modelo:** `redact_pii_before_model` shall mask CPFs, API keys, Bearer tokens, and corporate emails before any `LlmAgent` request (`INV-1`, `OKR-3`).
- **E01-REQ-02 — Extração estruturada da proposta:** WHEN `intake_and_research_agent` receives Markdown or extracted PDF text, `intake_and_research_agent` shall write a validated `ProposalSpec` to `Session.state["proposal_spec"]`.
- **E01-REQ-03 — Rejeição de entrada vazia ou inválida:** IF the input proposal text is empty or unparseable, THEN `intake_and_research_agent` shall return a validation error without calling the LLM.
- **E01-REQ-04 — Configuração via ambiente:** `ArchGuardSettings` shall resolve model IDs and runtime settings from environment variables.
- **E01-REQ-05 — Persistência de sessão:** `DatabaseSessionService` shall persist `Session.state` in SQLite for resumable audits.
- **E01-REQ-06 — Consulta RAG local:** WHEN `intake_and_research_agent` evaluates a `ProposalSpec`, `retrieve_policy` and `evaluate_retrieval` shall query `ChromaDB` and populate `Session.state["policy_context"]` (`OKR-2`).
- **E01-REQ-07 — Fallback MCP com degradação graciosa:** IF `evaluate_retrieval` marks local context insufficient, THEN `intake_and_research_agent` shall query `MCPToolset` read-only or log a gap on timeout/failure.
- **E01-REQ-08 (OKR-4) — Instrumentação de latência:** WHEN `intake_and_research_agent` finishes a run, OpenTelemetry tracing shall record stage latency without logging unredacted proposal text (`INV-1`).

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **1 — Safe Proposal Intake & PII Redaction** | Setup `uv`/Pydantic/SQLite, `redact_pii_before_model` P0, and `ProposalSpec` extraction | `E01-REQ-01`, `E01-REQ-02`, `E01-REQ-03`, `E01-REQ-04`, `E01-REQ-05`, `E01-REQ-08` | `INV-1`, `INV-3` | `OKR-3`, `OKR-4` |
| **2 — Local Policy RAG & Degraded MCP Fallback** | `ChromaDB` local policy retrieval, `evaluate_retrieval`, and read-only `MCPToolset` fallback | `E01-REQ-06`, `E01-REQ-07`, `E01-REQ-08` | `INV-1`, `INV-3` | `OKR-2`, `OKR-4` |

## Done when

- Testes unitários P0 confirmam 100% de mascaramento de PII/segredos sintéticos em `redact_pii_before_model` (`INV-1`, `OKR-3`).
- `intake_and_research_agent` preenche `proposal_spec` (`ProposalSpec`) e `policy_context` (`PolicyContext`) no `Session.state` via `retrieve_policy` -> `evaluate_retrieval` com fallback degradado quando `MCPToolset` falhar (`AD-5`).
- `pyproject.toml`, configuração via `ArchGuardSettings` (`AD-4`) e `ruff`/`pytest` passam no CI.

## Boundaries

- Non-goal: Revisores paralelos, loop de síntese de ADR (`E02`) e endpoint REST / gate HITL (`E03`).
- Touch point: `ProposalSpec`, `PolicyContext`, `redact_pii_before_model` e `ArchGuardSettings` — fornecidos para `E02` e `E03`.

## References

- parent — `_bmad-output/initiative-archguard-adk/initiative-archguard-adk.md`, section Capabilities
- prd — `_bmad-output/initiative-archguard-adk/prd-archguard-adk/prd-archguard-adk.md`, section Epic map (`E01`)
- companion — `_bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md`, section Capability map (`E01`)

## Notes

- Decision (2026-12-05): Skipped `prd-epic` and `arch-epic` for E01 because `prd-archguard-adk.md` and `arch-spine-archguard-adk.md` settle intake, PII redaction, RAG, and MCP fallback contracts.
- Decision (2026-12-05): Adopted local `ChromaDB` default embeddings, a local policy corpus directory, and optional read-only `MCPToolset` configuration via `ArchGuardSettings` (resolves `OQ-2`, `OQ-3` for MVP).
