---
type: epic
title: "HITL Gate, FastAPI & TEA Evals"
parent: "initiative-archguard-adk"
covers:
  - CAP-4
  - CAP-5
okrs:
  - OKR-1
  - OKR-2
  - OKR-3
  - OKR-4
invariants:
  - INV-1
  - INV-2
  - INV-3
  - INV-4
  - INV-5
sources:
  - _bmad-output/initiative-archguard-adk/initiative-archguard-adk.md
companions:
  - _bmad-output/initiative-archguard-adk/prd-archguard-adk/prd-archguard-adk.md
  - _bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md
after:
  - epic-core-intake-guardrails-rag
  - epic-parallel-audit-adr-synthesis
refined: true
status: done
risk: medium
---

# HITL Gate, FastAPI & TEA Evals

## Description

Implementa o gate humano (`require_architect_approval` bloqueando `publish_adr_artifact`), a API FastAPI com streaming SSE e retomada de sessão (`POST /sessions/{id}/approve`), `ArtifactService`, Dockerfile e a suíte `adk eval` (P0–P3) no CI (`AD-2`, `AD-6`).

## Outcome

Arquitetos aprovam e publicam ADRs versionados via API com pausa/retomada segura de sessão, enquanto o CI garante aderência contínua via testes P0–P3 e `adk eval`.

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-1 | % de critérios obrigatórios presentes no `ADRDocument` | Manual | >= 85% | >= 95% | >= 98% | `adk eval` com *golden dataset* | 1, 2 |
| OKR-2 | % de citações de normas internas verificáveis | N/A | 95% | 100% | 100% com seção exata | `adk eval` (`tool_trajectory_avg_score >= 0.90`) | 2 |
| OKR-3 | Ocorrências de PII/segredos enviados sem redação ao LLM | Manual | 0 | 0 | 0 | Testes P0 no CI | 2 |
| OKR-4 | Tempo médio para gerar `adr_draft` a partir da proposta | Dias | <= 90 s | <= 45 s | <= 25 s | Tracing OpenTelemetry / Runner ADK | 1, 2 |

## Invariants

- **INV-1 — Redação de PII:** `redact_pii_before_model` shall redact CPFs, API keys, Bearer tokens, and corporate emails before sending any prompt to an `LlmAgent`.
- **INV-2 — Gate humano (HITL):** IF `tool_context.state["hitl_approved"]` is not `True`, THEN `require_architect_approval` shall block `publish_adr_artifact` execution.
- **INV-3 — Orquestração determinística:** `archguard_orchestrator` shall execute macro stages via `SequentialAgent`, `ParallelAgent`, and `LoopAgent` instead of free LLM routing.
- **INV-4 — Loop limitado:** IF `quality_gate_critic` does not approve `adr_draft` within 3 iterations, THEN `adr_synthesis_loop` shall terminate at `max_iterations=3`.
- **INV-5 — Citação obrigatória:** Every P0 and P1 risk in `adr_draft` shall include a concrete mitigation and cite a retrieved policy or MCP source (`OKR-2`).

## Requirements

- **E03-REQ-01 — Bloqueio HITL antes da publicação:** IF `tool_context.state["hitl_approved"]` is not `True`, THEN `require_architect_approval` shall block `publish_adr_artifact` (`INV-2`).
- **E03-REQ-02 — Aprovação REST e publicação versionada:** WHEN `POST /sessions/{id}/approve` sets `hitl_approved = True`, `publish_adr_artifact` shall persist the versioned ADR in `ArtifactService` (`OKR-1`).
- **E03-REQ-03 — API FastAPI com SSE e container:** FastAPI shall expose audit submission and SSE event streaming in a Docker container using `DatabaseSessionService` (`OKR-4`).
- **E03-REQ-04 — Suíte `adk eval` no CI:** `adk eval` shall verify golden datasets in CI with response adherence `>= 0.85` and `tool_trajectory_avg_score >= 0.90` (`OKR-1`, `OKR-2`).
- **E03-REQ-05 — Portões P0–P3 no CI:** CI pipeline shall run `ruff` and `pytest` P0–P3 suites confirming zero PII leakage and zero unapproved ADR writes (`OKR-3`).

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **1 — HITL Approval Gate & FastAPI Streaming API** | `require_architect_approval`, `ArtifactService`, FastAPI SSE + `POST /sessions/{id}/approve`, and `Dockerfile` | `E03-REQ-01`, `E03-REQ-02`, `E03-REQ-03` | `INV-1`, `INV-2`, `INV-3` | `OKR-1`, `OKR-4` |
| **2 — Continuous TEA Eval Suite & CI Gates** | Golden `adk eval` suite (`>= 0.85` / `>= 0.90`), P0–P3 regression tests, and CI workflow | `E03-REQ-04`, `E03-REQ-05` | `INV-1`, `INV-2`, `INV-4`, `INV-5` | `OKR-1`, `OKR-2`, `OKR-3`, `OKR-4` |

## Done when

- Teste de integração P0 confirma bloqueio de `publish_adr_artifact` quando `hitl_approved != True` e publicação versionada no `ArtifactService` após `POST /sessions/{id}/approve` (`INV-2`, `AD-6`).
- API FastAPI sobe em container Docker com SQLite/ChromaDB locais e suporta retomada de sessão por ID (`AD-2`).
- Suíte `adk eval` atinge `>= 0.85` no gate de CI e `tool_trajectory_avg_score >= 0.90` (`OKR-1`, `OKR-2`).

## Boundaries

- Non-goal: Integração Jira/Confluence (v2+) e SSO corporativo completo (v2+).
- Touch point: Consome `DatabaseSessionService` e `redact_pii_before_model` de `E01` e `adr_draft` / `adr_synthesis_loop` de `E02`.

## References

- parent — `_bmad-output/initiative-archguard-adk/initiative-archguard-adk.md`, section Capabilities
- prd — `_bmad-output/initiative-archguard-adk/prd-archguard-adk/prd-archguard-adk.md`, section Epic map (`E03`)
- companion — `_bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md`, section Capability map (`E03`)

## Notes

- Decision (2026-12-05): Skipped `prd-epic` and `arch-epic` for E03 because `prd-archguard-adk.md` and `arch-spine-archguard-adk.md` (`AD-2`, `AD-6`) settle HITL REST resume, `ArtifactService`, and `adk eval` gates.
