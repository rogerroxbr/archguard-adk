---
id: 2
type: story
title: "Session History, ADR Download & Version Diff"
parent: "epic-web-ui-rfp-adr"
covers:
  - E04-REQ-04
  - E04-REQ-05
okrs:
  - OKR-1
invariants:
  - INV-1
context:
  - AGENTS.md
  - _bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md
after:
  - 1
  - epic-hitl-gate-fastapi-tea-evals
refined: true
hitl: false
risk: medium
---

# Session History, ADR Download & Version Diff

## Description

Adiciona listagem de sessões (`GET /sessions`), download/consulta de artefatos publicados no `ArtifactService` (`GET /sessions/{id}/artifact` com suporte a versão e listagem de versões), e integra histórico de sessões, botão de download do `adr.md` e comparação visual entre versões na Web UI em `/`.

## Requirements

- **E04-REQ-04 (OKR-1) — Listagem de sessões e download de artefato:** FastAPI shall expose `GET /sessions` (listing sessions for `user_id` with `session_id`, `session_status`, `has_adr_draft`, `published_artifact`) and `GET /sessions/{id}/artifact` (returning persisted Markdown or version list from `ArtifactService`, or `404` `ErrorEnvelope` when missing).
- **E04-REQ-05 (OKR-1) — Histórico e comparação de versões na UI:** WHEN a session has published ADR versions, the Web UI shall allow selecting any session from history, downloading the `adr.md` artifact, and comparing two artifact versions side-by-side or as unified diff.

## Invariants & Boundaries

- Binding invariants: `INV-1` (Redação de PII / sem exposição de payload bruto não redigido na listagem e sanitização de `filename` contra path traversal).
- Must not change: Preserva `FileArtifactService` (`E03`) e contratos existentes de `POST /sessions` e `POST /sessions/{id}/approve`.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E04-REQ-04 | `GET /sessions?user_id=...` e `GET /sessions/{id}/artifact` | Retorna lista de sessões e conteúdo Markdown `text/markdown` (`Content-Disposition`) ou `404` `ErrorEnvelope` | `uv run pytest` (`TestClient`) |
| E04-REQ-05 | Sessão com versões `0` e `1` no `ArtifactService` | `GET /sessions/{id}/artifact?version=0` e `?version=1` retornam versões distintas e UI exibe seletor/diff | `uv run pytest` (`TestClient`) |

Verify: `uv run ruff check .` e `uv run pytest -q` validam listagem de sessões, download versionado, `404` `ErrorEnvelope` e UI de histórico/diff.

## References

- parent — `_bmad-output/initiative-archguard-adk/tickets/epic-web-ui-rfp-adr/epic-web-ui-rfp-adr.md`, section Requirements
- architecture — `_bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md` (`AD-2`, `AD-6`)
- context — `AGENTS.md`
