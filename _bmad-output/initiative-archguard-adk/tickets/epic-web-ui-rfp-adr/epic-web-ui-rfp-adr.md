---
type: epic
title: "Web UI for RFP Submission & ADR Review"
parent: "initiative-archguard-adk"
covers:
  - CAP-6
okrs:
  - OKR-1
  - OKR-4
invariants:
  - INV-1
  - INV-2
sources:
  - _bmad-output/initiative-archguard-adk/initiative-archguard-adk.md
companions:
  - _bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md
after:
  - epic-hitl-gate-fastapi-tea-evals
refined: true
risk: medium
---

# Web UI for RFP Submission & ADR Review

## Description

Entrega uma interface web leve servida diretamente pelo FastAPI em `/` (sem processo separado de frontend), permitindo ao usuário enviar pedidos/RFPs, acompanhar o progresso em tempo real via SSE, revisar o rascunho da ADR, executar a aprovação humana (HITL), consultar sessões anteriores, baixar o `adr.md` publicado e comparar versões no `ArtifactService`.

## Outcome

Tech Leads e Arquitetos utilizam o ArchGuard diretamente pelo navegador (em `/` no mesmo container `uvicorn`), submetendo RFPs e obtendo ADRs revisadas, aprovadas e versionadas ponta a ponta sem depender de chamadas manuais via `curl`.

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-1 | % de critérios obrigatórios presentes no `ADRDocument` exibido/baixado | API JSON apenas | >= 85% | >= 95% | >= 98% | Renderização completa de `ADRDocument` na UI e download do `adr.md` publicado | 1, 2 |
| OKR-4 | Tempo médio para gerar `adr_draft` a partir da proposta | Chamadas manuais REST/SSE | <= 90 s | <= 45 s | <= 25 s | Streaming SSE ao vivo exibido na UI desde `session_started` até `completed` | 1 |

## Invariants

- **INV-1 — Redação de PII:** A interface e os novos endpoints de leitura/listagem não devem expor PII bruto nem segredos antes da redação do `before_model_callback`, e devem sanitizar conteúdo renderizado na UI contra XSS.
- **INV-2 — Gate humano (HITL):** Nenhuma ação na UI pode publicar ou aprovar automaticamente a ADR; a publicação exige clique explícito do arquiteto acionando `POST /sessions/{id}/approve`.

## Requirements

- **E04-REQ-01 (OKR-4) — Interface de submissão e streaming SSE:** WHEN the user opens `GET /`, FastAPI shall serve a web UI where submitting an RFP/proposal triggers `POST /sessions` (`stream=True`) and displays live SSE stage updates (`session_started`, `stage`, `completed`, `error`).
- **E04-REQ-02 (OKR-1) — Visualização do rascunho de ADR:** WHEN `adr_draft` is available in the session, the web UI shall render `title`, `status`, `context`, `decision`, `consequences`, `risks` (with severity, mitigation, and sources), and `policy_references`.
- **E04-REQ-03 (INV-2) — Aprovação HITL pela interface:** WHEN the user clicks Approve in the web UI (`awaiting_hitl`), the UI shall call `POST /sessions/{id}/approve` and reflect the `completed` status and published artifact metadata (`filename`, `version`).
- **E04-REQ-04 (OKR-1) — Listagem de sessões e download do ADR:** FastAPI shall expose `GET /sessions` (listing sessions for a `user_id`) and `GET /sessions/{id}/artifact` (returning the persisted Markdown ADR from `ArtifactService`), both accessible from the web UI.
- **E04-REQ-05 (OKR-1) — Comparação de versões do artefato:** WHEN an ADR has multiple published versions in `ArtifactService`, `GET /sessions/{id}/artifact` and the web UI shall allow selecting versions and viewing differences between them.

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **1 — RFP Submission, SSE Stream & HITL Review UI** | `GET /` Web UI for RFP submission, live SSE progress, `ADRDocument` viewer, and explicit HITL approve button | `E04-REQ-01`, `E04-REQ-02`, `E04-REQ-03` | `INV-1`, `INV-2` | `OKR-1`, `OKR-4` |
| **2 — Session History, ADR Download & Version Diff** | `GET /sessions`, `GET /sessions/{id}/artifact`, version selector/diff in UI, and Markdown download | `E04-REQ-04`, `E04-REQ-05` | `INV-1` | `OKR-1` |

## Done when

- `GET /` serve a interface web no mesmo servidor FastAPI (`uvicorn`) e `tests/` validam submissão, SSE, aprovação HITL, listagem de sessões, download do `adr.md` e comparação de versões.
- `uv run ruff check .` e `uv run pytest -q` passam com zero erros após as duas stories.

## Boundaries

- Non-goal: SPA em framework JS externo com build Node/Vite separado, autenticação corporativa SSO (v2+) ou integração Jira/Confluence (v2+).
- Touch point: Consome `POST /sessions`, `GET /sessions/{id}`, `POST /sessions/{id}/approve`, `DatabaseSessionService` e `FileArtifactService` de `E03`.

## References

- parent — `_bmad-output/initiative-archguard-adk/initiative-archguard-adk.md`, section Capabilities (`CAP-6`)
- companion — `_bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md` (`AD-2`, `AD-6`)

## Notes

- Decision (2026-12-06): Skipped formal `ux-epic` discovery with Sally (`bmad-agent-ux-designer`) and `prd-epic` per user choice; adopted lightweight Web UI served directly by FastAPI at `/` (over Streamlit) in 2 stories (`4.1` submission/SSE/HITL review, `4.2` session history/download/version comparison).
