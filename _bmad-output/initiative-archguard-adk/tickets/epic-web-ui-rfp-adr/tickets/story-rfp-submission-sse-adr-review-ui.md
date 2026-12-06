---
id: 1
type: story
title: "RFP Submission, SSE Stream & HITL Review UI"
parent: "epic-web-ui-rfp-adr"
covers:
  - E04-REQ-01
  - E04-REQ-02
  - E04-REQ-03
okrs:
  - OKR-1
  - OKR-4
invariants:
  - INV-1
  - INV-2
context:
  - AGENTS.md
  - _bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md
after:
  - epic-hitl-gate-fastapi-tea-evals
refined: true
hitl: true
risk: medium
---

# RFP Submission, SSE Stream & HITL Review UI

## Description

Serve uma interface web leve diretamente em `GET /` no FastAPI (`src/archguard/api/app.py` + `src/archguard/api/ui.py` ou `static/`), permitindo que o usuário envie uma proposta/RFP, acompanhe os eventos SSE ao vivo, visualize o `ADRDocument` estruturado e execute a aprovação HITL explícita via `POST /sessions/{id}/approve`.

## Requirements

- **E04-REQ-01 (OKR-4) — Submissão e streaming SSE na UI:** WHEN the user accesses `GET /`, FastAPI shall serve an HTML Web UI (`text/html`) that submits proposals to `POST /sessions` (`stream=True`) and renders live SSE events (`session_started`, `stage`, `completed`, `error`).
- **E04-REQ-02 (OKR-1) — Visualização segura do `ADRDocument`:** WHEN `GET /sessions/{id}` returns `adr_draft`, the Web UI shall display `title`, `status`, `context`, `decision`, `consequences`, `risks` (severity, mitigation, sources), and `policy_references` using safe DOM escaping (zero raw HTML injection).
- **E04-REQ-03 (INV-2) — Aprovação HITL explícita:** WHEN the session is in `awaiting_hitl`, the Web UI shall enable an explicit Approve control (with optional approver/filename/comment) that calls `POST /sessions/{id}/approve` and updates the UI to `completed` with `published_artifact` metadata.

## Invariants & Boundaries

- Binding invariants: `INV-1` (Redação de PII / renderização segura sem vazamento ou XSS), `INV-2` (Gate humano HITL explícito — nunca auto-aprovar na UI).
- Must not change: Preserva os contratos JSON/SSE de `POST /sessions`, `GET /sessions/{id}` e `POST /sessions/{id}/approve` (`E03`).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E04-REQ-01 | `GET /` e submissão via UI | `GET /` retorna `200 text/html` com formulário de RFP, cliente SSE e painéis de etapa/ADR | `uv run pytest` (`TestClient`) |
| E04-REQ-02 / E04-REQ-03 | Sessão `awaiting_hitl` aprovada pela UI | Botão de aprovação aciona `POST /sessions/{id}/approve` e exibe `completed` + `published_artifact` | `uv run pytest` (`TestClient`) |

Verify: `uv run ruff check .` e `uv run pytest -q` validam `GET /` e integração com os endpoints `POST /sessions`, `GET /sessions/{id}` e `POST /sessions/{id}/approve`.

## References

- parent — `_bmad-output/initiative-archguard-adk/tickets/epic-web-ui-rfp-adr/epic-web-ui-rfp-adr.md`, section Requirements
- architecture — `_bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md` (`AD-6`)
- context — `AGENTS.md`
