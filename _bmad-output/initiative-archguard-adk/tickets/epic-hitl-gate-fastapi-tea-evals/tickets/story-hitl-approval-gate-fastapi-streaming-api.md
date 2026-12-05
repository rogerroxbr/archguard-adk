---
id: 1
type: story
title: "HITL Approval Gate & FastAPI Streaming API"
parent: "epic-hitl-gate-fastapi-tea-evals"
covers:
  - E03-REQ-01
  - E03-REQ-02
  - E03-REQ-03
okrs:
  - OKR-1
  - OKR-4
invariants:
  - INV-1
  - INV-2
  - INV-3
context:
  - AGENTS.md
  - _bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md
after:
  - epic-core-intake-guardrails-rag
  - epic-parallel-audit-adr-synthesis
refined: true
hitl: true
risk: high
---

# HITL Approval Gate & FastAPI Streaming API

## Description

Implementa o callback `require_architect_approval` bloqueando `publish_adr_artifact` sem aprovação humana, os endpoints FastAPI (submissão com SSE e retomada via `POST /sessions/{id}/approve`), persistência versionada no `ArtifactService` e `Dockerfile`.

## Requirements

- **E03-REQ-01 — Bloqueio HITL antes da publicação:** IF `tool_context.state["hitl_approved"]` is not `True`, THEN `require_architect_approval` shall block `publish_adr_artifact`.
- **E03-REQ-02 (OKR-1) — Aprovação REST e publicação versionada:** WHEN `POST /sessions/{id}/approve` sets `hitl_approved = True`, `publish_adr_artifact` shall persist the versioned ADR in `ArtifactService`.
- **E03-REQ-03 (OKR-4) — API FastAPI com SSE e container:** FastAPI shall expose audit submission and SSE event streaming in a Docker container using `DatabaseSessionService`.

## Invariants & Boundaries

- Binding invariants: `INV-1` (Redação de PII), `INV-2` (Gate humano HITL), `INV-3` (Orquestração determinística).
- Must not change: Preserva `DatabaseSessionService` (`E01`) e contratos `ADRDocument` (`E02`).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E03-REQ-01 | Chamada a `publish_adr_artifact` com `hitl_approved` ausente ou `False` | `before_tool_callback` bloqueia execução e mantém sessão em `awaiting_hitl` | `uv run pytest` (teste P0) |
| E03-REQ-02 | Arquiteto envia `POST /sessions/{id}/approve` | `hitl_approved = True`, ADR versionado salvo no `ArtifactService` e sessão concluída | `uv run pytest` (integração FastAPI) |
| E03-REQ-03 | Submissão via FastAPI em container Docker | Streaming SSE emite eventos de etapas e sessão é retomável por ID | `docker build` + `uv run pytest` |

Verify: `uv run pytest` valida bloqueio HITL sem aprovação, publicação versionada após `POST /sessions/{id}/approve` e subida do container Docker.

## References

- parent — `_bmad-output/initiative-archguard-adk/tickets/epic-hitl-gate-fastapi-tea-evals/epic-hitl-gate-fastapi-tea-evals.md`, section Requirements
- architecture — `_bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md` (AD-2, AD-6)
- context — `AGENTS.md`
