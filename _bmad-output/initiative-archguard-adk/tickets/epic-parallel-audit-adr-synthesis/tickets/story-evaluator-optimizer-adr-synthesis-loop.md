---
id: 2
type: story
title: "Evaluator-Optimizer ADR Synthesis Loop"
parent: "epic-parallel-audit-adr-synthesis"
covers:
  - E02-REQ-04
  - E02-REQ-05
  - E02-REQ-06
  - E02-REQ-07
okrs:
  - OKR-1
  - OKR-2
  - OKR-4
invariants:
  - INV-3
  - INV-4
  - INV-5
context:
  - AGENTS.md
  - _bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md
after:
  - 1
  - epic-core-intake-guardrails-rag
refined: true
hitl: false
risk: medium
---

# Evaluator-Optimizer ADR Synthesis Loop

## Description

Implementa o `adr_synthesis_loop` (`LoopAgent`, `max_iterations=3`) combinando `adr_writer` e `quality_gate_critic` para consolidar os três pareceres em `ADRDocument` com riscos P0/P1 mitigados e fontes citadas.

## Requirements

- **E02-REQ-04 (OKR-1) — Síntese do ADR:** WHEN specialist reviews finish, `adr_writer` shall consolidate all findings into `Session.state["adr_draft"]` (`ADRDocument`).
- **E02-REQ-05 (OKR-2) — Gate crítico de grounding:** `quality_gate_critic` shall verify that every P0 and P1 risk in `adr_draft` cites a mitigation and retrieved source.
- **E02-REQ-06 — Parada determinística do loop:** IF `quality_gate_critic` rejects `adr_draft` across 3 cycles, THEN `adr_synthesis_loop` shall terminate at `max_iterations=3`.
- **E02-REQ-07 (OKR-4) — Telemetria de etapas:** WHEN `adr_synthesis_loop` completes, OpenTelemetry tracing shall record stage latency without PII.

## Invariants & Boundaries

- Binding invariants: `INV-3` (Orquestração determinística), `INV-4` (Loop limitado), `INV-5` (Citação obrigatória).
- Must not change: Não publica artefato final nem implementa gate HITL (`E03`).

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E02-REQ-04 / E02-REQ-05 | Pareceres completos e fontes em `policy_context` | `adr_draft` validado em `ADRDocument` e `quality_gate_critic` encerra com `escalate=True` | `uv run pytest` |
| E02-REQ-06 | Proposta incompleta gerando críticas repetidas | `adr_synthesis_loop` encerra exatamente após 3 iterações sem timeout | `uv run pytest` (teste P2) |
| E02-REQ-07 | Execução do loop | Span OpenTelemetry registra latência sem PII | `uv run pytest` |

Verify: `uv run pytest` valida geração de `ADRDocument`, verificação de citações P0/P1 e parada determinística em `max_iterations=3`.

## References

- parent — `_bmad-output/initiative-archguard-adk/tickets/epic-parallel-audit-adr-synthesis/epic-parallel-audit-adr-synthesis.md`, section Requirements
- architecture — `_bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md` (AD-1, AD-3)
- context — `AGENTS.md`
