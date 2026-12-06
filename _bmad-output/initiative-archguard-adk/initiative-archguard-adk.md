---
type: initiative
title: "ArchGuard ADK — Auditoria Multiagente de Propostas Técnicas"
okrs:
  - OKR-1
  - OKR-2
  - OKR-3
  - OKR-4
sources:
  - _bmad-output/initiative-archguard-adk/prd-archguard-adk/prd-archguard-adk.md
  - _bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md
companions:
  - _bmad-output/initiative-archguard-adk/prd-archguard-adk/prd-archguard-adk.md
  - _bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md
risk: medium
---

# ArchGuard ADK — Auditoria Multiagente de Propostas Técnicas

## Description

Serviço Python construído com Google ADK que automatiza a pré-auditoria técnica de propostas (Markdown/PDF) cruzando normas internas (`ChromaDB`) e fallback `MCPToolset`, executando revisões paralelas (Arquitetura, Segurança/LGPD, FinOps), refinando em loop *Evaluator-Optimizer* e exigindo aprovação humana (HITL) antes de publicar o ADR final, conforme [PRD](_bmad-output/initiative-archguard-adk/prd-archguard-adk/prd-archguard-adk.md) e [Architecture Spine](_bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md).

## Outcome

Tech Leads e Enterprise Architects submetem propostas técnicas e recebem ADRs estruturados, rastreáveis e aprovados por humano em até 45 segundos, com zero vazamento de PII e zero alucinação normativa.

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Children |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-1 | % de critérios obrigatórios presentes no `ADRDocument` | Manual / variável | >= 85% | >= 95% | >= 98% | `adk eval` com *golden dataset* no CI e por release | E02, E03 |
| OKR-2 | % de citações de normas internas verificáveis (sem alucinação) | N/A | 95% | 100% | 100% com citação de seção exata | Checagem de *grounding* no `quality_gate_critic` + `adk eval` (`tool_trajectory_avg_score >= 0.90`) | E01, E02, E03 |
| OKR-3 | Ocorrências de PII/segredos enviados sem redação ao LLM | Manual | 0 | 0 | 0 com auditoria automática | Testes unitários P0 no `before_model_callback` no CI a cada PR | E01 |
| OKR-4 | Tempo médio para gerar `adr_draft` a partir da proposta | Dias (manual) | <= 90 s | <= 45 s | <= 25 s | Tracing OpenTelemetry / Runner ADK em execução E2E | E01, E02, E03 |

## Capabilities

| ID | Capability / Workstream | Owning Children | OKRs Moved |
| --- | --- | --- | --- |
| CAP-1 | Ingestão Segura & Grounding (`ProposalSpec`, redação PII, `ChromaDB` + fallback `MCPToolset`) | E01 | OKR-2, OKR-3, OKR-4 |
| CAP-2 | Auditoria Multi-Especialista (revisão paralela de Arquitetura, Segurança/LGPD e FinOps) | E02 | OKR-1, OKR-4 |
| CAP-3 | Síntese & Quality Gate (`ADRDocument` em loop limitado com crítico de grounding) | E02 | OKR-1, OKR-2, OKR-4 |
| CAP-4 | Controle Humano & API (gate HITL em `publish_adr_artifact`, FastAPI SSE e persistência) | E03 | OKR-1 |
| CAP-5 | Avaliabilidade Contínua (`adk eval` e testes P0–P3 no CI) | E03 | OKR-1, OKR-2, OKR-3 |
| CAP-6 | Interface Web RFP/ADR (submissão, streaming SSE, revisão/aprovação HITL e histórico/download) | E04 | OKR-1, OKR-4 |

## Invariants

- **INV-1 — Redação de PII:** `redact_pii_before_model` shall redact CPFs, API keys, Bearer tokens, and corporate emails before sending any prompt to an `LlmAgent`.
- **INV-2 — Gate humano (HITL):** IF `tool_context.state["hitl_approved"]` is not `True`, THEN `require_architect_approval` shall block `publish_adr_artifact` execution.
- **INV-3 — Orquestração determinística:** `archguard_orchestrator` shall execute macro stages via `SequentialAgent`, `ParallelAgent`, and `LoopAgent` instead of free LLM routing.
- **INV-4 — Loop limitado:** IF `quality_gate_critic` does not approve `adr_draft` within 3 iterations, THEN `adr_synthesis_loop` shall terminate at `max_iterations=3`.
- **INV-5 — Citação obrigatória:** Every P0 and P1 risk in `adr_draft` shall include a concrete mitigation and cite a retrieved policy or MCP source (`OKR-2`).

## Done when

- `adk eval` atinge cobertura >= 85% (`OKR-1` Passable) / >= 95% (`Good`) e `tool_trajectory_avg_score >= 0.90` (`OKR-2`) no CI.
- Suíte P0 confirma 0 vazamentos de PII no `before_model_callback` (`INV-1`, `OKR-3`) e bloqueio de `publish_adr_artifact` sem `hitl_approved == True` (`INV-2`).
- Tracing OpenTelemetry confirma latência média de `adr_draft` <= 90 s (`OKR-4` Passable) / <= 45 s (`Good`) com encerramento determinístico em até 3 iterações (`INV-3`, `INV-4`).
- Todo risco P0/P1 nos ADRs gerados cita mitigação e fonte verificável (`INV-5`, `OKR-2`).

## Boundaries

- Non-goal: Publicação direta de ADRs no Jira/Confluence (v2+), autenticação SSO corporativa completa (v2+) e análise estática de repositórios inteiros de código.
- Touch point: `ProposalSpec`, `PolicyContext` e `redact_pii_before_model` — consumidos por `E02` e `E03`; owner: `E01`.
- Touch point: `SpecialistReview`, `ADRDocument` e `CriticVerdict` — consumidos por `E03`; owner: `E02`.
- Touch point: `DatabaseSessionService`, `ArtifactService` e endpoint HITL — sustentam retomada de sessão; owner: `E03`.
- Touch point: Web UI servida em `/` pelo FastAPI — consome `POST /sessions`, `GET /sessions/{id}`, `POST /sessions/{id}/approve` e `ArtifactService`; owner: `E04`.

## References

- prd — `_bmad-output/initiative-archguard-adk/prd-archguard-adk/prd-archguard-adk.md`, section Capabilities Matrix & Epic map
- companion — `_bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md`

## Notes

- Assumption: Aprovadores finais dos OKRs são Enterprise Architecture Lead e Security Lead (`OQ-1` / PRD).
- Assumption: Pisos Passable de `OKR-1` (`>= 85%`), `OKR-2` (`95%`) e `OKR-4` (`<= 90 s`) adotados conforme PRD.
- Assumption: `AD-4` (modelos via `ArchGuardSettings`), `AD-5` (`ChromaDB` embutido em dev com fallback degradado de MCP) e `AD-6` (gate HITL via `POST /sessions/{id}/approve`) adotados conforme Architecture Spine.
- Open question: Confirmar provedor de embeddings local do `ChromaDB` (`E01`), lista de servidores MCP permitidos (`OQ-3` / `E01`) e curadoria do corpus normativo inicial (`OQ-2` / `E01`).
