---
id: 2
type: story
title: "Continuous TEA Eval Suite & CI Gates"
parent: "epic-hitl-gate-fastapi-tea-evals"
covers:
  - E03-REQ-04
  - E03-REQ-05
okrs:
  - OKR-1
  - OKR-2
  - OKR-3
  - OKR-4
invariants:
  - INV-1
  - INV-2
  - INV-4
  - INV-5
context:
  - AGENTS.md
  - _bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md
after:
  - 1
  - epic-core-intake-guardrails-rag
  - epic-parallel-audit-adr-synthesis
refined: true
hitl: false
risk: medium
---

# Continuous TEA Eval Suite & CI Gates

## Description

Cria os *golden datasets* sintéticos em `evals/` e configura os portões de CI (`ruff`, suíte `pytest` P0–P3 e `adk eval`) garantindo cobertura de critérios, trajetória de ferramentas e zero vazamento de PII.

## Requirements

- **E03-REQ-04 (OKR-1, OKR-2) — Suíte `adk eval` no CI:** `adk eval` shall verify golden datasets in CI with response adherence `>= 0.85` and `tool_trajectory_avg_score >= 0.90`.
- **E03-REQ-05 (OKR-3, OKR-4) — Portões P0–P3 no CI:** CI pipeline shall run `ruff` and `pytest` P0–P3 suites confirming zero PII leakage and zero unapproved ADR writes.

## Invariants & Boundaries

- Binding invariants: `INV-1` (Redação de PII), `INV-2` (Gate humano HITL), `INV-4` (Loop limitado), `INV-5` (Citação obrigatória).
- Must not change: Usa exclusivamente payloads sintéticos nos datasets (`AGENTS.md` Policy).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E03-REQ-04 | Execução de `adk eval` sobre `evals/` sintéticos | Aderência `>= 0.85` e `tool_trajectory_avg_score >= 0.90` | `uv run adk eval` |
| E03-REQ-05 | Pipeline de CI executando `ruff` e `pytest` P0–P3 | 0 falhas de lint, 0 vazamentos PII, 0 publicações sem HITL, parada em 3 ciclos | `uv run ruff check . && uv run pytest` |

Verify: `uv run ruff check .`, `uv run pytest` e `uv run adk eval` passam com os limiares configurados no CI.

## References

- parent — `_bmad-output/initiative-archguard-adk/tickets/epic-hitl-gate-fastapi-tea-evals/epic-hitl-gate-fastapi-tea-evals.md`, section Requirements
- architecture — `_bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md`
- context — `AGENTS.md`
