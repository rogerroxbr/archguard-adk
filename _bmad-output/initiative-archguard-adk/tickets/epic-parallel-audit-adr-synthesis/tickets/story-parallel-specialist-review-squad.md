---
id: 1
type: story
title: "Parallel Specialist Review Squad"
parent: "epic-parallel-audit-adr-synthesis"
covers:
  - E02-REQ-01
  - E02-REQ-02
  - E02-REQ-03
  - E02-REQ-07
okrs:
  - OKR-1
  - OKR-4
invariants:
  - INV-1
  - INV-3
context:
  - AGENTS.md
  - _bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md
after:
  - epic-core-intake-guardrails-rag
refined: true
hitl: false
risk: medium
---

# Parallel Specialist Review Squad

## Description

Implementa o `parallel_review_squad` (`ParallelAgent`) com `architecture_reviewer`, `security_compliance_reviewer` e `finops_reviewer` gravando pareceres `SpecialistReview` em `Session.state` com redação de PII.

## Requirements

- **E02-REQ-01 — Auditoria paralela:** WHEN `proposal_spec` is available, `parallel_review_squad` shall run `architecture_reviewer`, `security_compliance_reviewer`, and `finops_reviewer` concurrently.
- **E02-REQ-02 — Contratos de parecer:** Each specialist reviewer shall write a validated `SpecialistReview` to its dedicated `Session.state` key (`arch_review`, `sec_review`, `finops_review`).
- **E02-REQ-03 — Proteção PII nos revisores:** Every specialist `LlmAgent` shall attach `redact_pii_before_model` before invoking any model.
- **E02-REQ-07 (OKR-4) — Telemetria de etapas:** WHEN `parallel_review_squad` completes, OpenTelemetry tracing shall record stage latency without PII.

## Invariants & Boundaries

- Binding invariants: `INV-1` (Redação de PII), `INV-3` (Orquestração determinística).
- Must not change: Preserva `ProposalSpec`, `PolicyContext` e `redact_pii_before_model` do `E01`.

## Verification

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E02-REQ-01 / E02-REQ-02 | `proposal_spec` e `policy_context` válidos | `arch_review`, `sec_review` e `finops_review` gravados no `Session.state` | `uv run pytest` |
| E02-REQ-03 | `proposal_spec` com PII residual sintético | `redact_pii_before_model` mascara antes de cada chamada especialista | `uv run pytest` (teste P0) |
| E02-REQ-07 | Execução do `parallel_review_squad` | Span OpenTelemetry registra latência sem PII | `uv run pytest` |

Verify: `uv run pytest` valida execução paralela dos três revisores, schemas `SpecialistReview` e anexação obrigatória do guardrail PII.

## References

- parent — `_bmad-output/initiative-archguard-adk/tickets/epic-parallel-audit-adr-synthesis/epic-parallel-audit-adr-synthesis.md`, section Requirements
- architecture — `_bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md` (AD-1, AD-3, AD-4)
- context — `AGENTS.md`
