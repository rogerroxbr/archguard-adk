---
type: epic
title: "Parallel Audit & ADR Synthesis"
parent: "initiative-archguard-adk"
covers:
  - CAP-2
  - CAP-3
okrs:
  - OKR-1
  - OKR-2
  - OKR-4
invariants:
  - INV-1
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
refined: true
status: done
risk: medium
---

# Parallel Audit & ADR Synthesis

## Description

Implementa o `parallel_review_squad` (`architecture_reviewer`, `security_compliance_reviewer`, `finops_reviewer`) e o `adr_synthesis_loop` (`adr_writer` + `quality_gate_critic` com `max_iterations=3`) gravando contratos tipados no `Session.state` (`AD-1`, `AD-3`, `AD-4`).

## Outcome

A partir de `proposal_spec` e `policy_context`, três especialistas auditam em paralelo e o loop escritor/crítico produz `adr_draft` (`ADRDocument`) com riscos P0–P3 mitigados e fontes citadas em no máximo 3 iterações.

## OKRs

| ID | Measure | Baseline | Passable | Good | Excellent | How Measured | Owning Stories |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OKR-1 | % de critérios obrigatórios presentes no `ADRDocument` | Manual | >= 85% | >= 95% | >= 98% | `adk eval` com *golden dataset* | 1, 2 |
| OKR-2 | % de citações de normas internas verificáveis | N/A | 95% | 100% | 100% com seção exata | Checagem no `quality_gate_critic` + `adk eval` | 2 |
| OKR-4 | Tempo médio para gerar `adr_draft` a partir da proposta | Dias | <= 90 s | <= 45 s | <= 25 s | Tracing OpenTelemetry / Runner ADK | 1, 2 |

## Invariants

- **INV-1 — Redação de PII:** `redact_pii_before_model` shall redact CPFs, API keys, Bearer tokens, and corporate emails before sending any prompt to an `LlmAgent`.
- **INV-3 — Orquestração determinística:** `archguard_orchestrator` shall execute macro stages via `SequentialAgent`, `ParallelAgent`, and `LoopAgent` instead of free LLM routing.
- **INV-4 — Loop limitado:** IF `quality_gate_critic` does not approve `adr_draft` within 3 iterations, THEN `adr_synthesis_loop` shall terminate at `max_iterations=3`.
- **INV-5 — Citação obrigatória:** Every P0 and P1 risk in `adr_draft` shall include a concrete mitigation and cite a retrieved policy or MCP source (`OKR-2`).

## Requirements

- **E02-REQ-01 — Auditoria paralela:** WHEN `proposal_spec` is available, `parallel_review_squad` shall run `architecture_reviewer`, `security_compliance_reviewer`, and `finops_reviewer` concurrently.
- **E02-REQ-02 — Contratos de parecer:** Each specialist reviewer shall write a validated `SpecialistReview` to its dedicated `Session.state` key (`arch_review`, `sec_review`, `finops_review`).
- **E02-REQ-03 — Proteção PII nos revisores:** Every specialist `LlmAgent` shall attach `redact_pii_before_model` before invoking any model (`INV-1`).
- **E02-REQ-04 — Síntese do ADR:** WHEN specialist reviews finish, `adr_writer` shall consolidate all findings into `Session.state["adr_draft"]` (`ADRDocument`) (`OKR-1`).
- **E02-REQ-05 — Gate crítico de grounding:** `quality_gate_critic` shall verify that every P0 and P1 risk in `adr_draft` cites a mitigation and retrieved source (`INV-5`, `OKR-2`).
- **E02-REQ-06 — Parada determinística do loop:** IF `quality_gate_critic` rejects `adr_draft` across 3 cycles, THEN `adr_synthesis_loop` shall terminate at `max_iterations=3` (`INV-4`).
- **E02-REQ-07 (OKR-4) — Telemetria de etapas:** WHEN `parallel_review_squad` or `adr_synthesis_loop` completes, OpenTelemetry tracing shall record stage latency without PII.

## Story Coverage Matrix

| Story | Chunky Vertical Slice | Requirements Covered | Binding Invariants | OKRs Moved |
| --- | --- | --- | --- | --- |
| **1 — Parallel Specialist Review Squad** | `parallel_review_squad` (`Arch`, `Sec`, `FinOps`) writing typed `SpecialistReview` outputs | `E02-REQ-01`, `E02-REQ-02`, `E02-REQ-03`, `E02-REQ-07` | `INV-1`, `INV-3` | `OKR-1`, `OKR-4` |
| **2 — Evaluator-Optimizer ADR Synthesis Loop** | `adr_writer` + `quality_gate_critic` in `LoopAgent` (`max_iterations=3`) producing `adr_draft` | `E02-REQ-04`, `E02-REQ-05`, `E02-REQ-06`, `E02-REQ-07` | `INV-3`, `INV-4`, `INV-5` | `OKR-1`, `OKR-2`, `OKR-4` |

## Done when

- `parallel_review_squad` grava `arch_review`, `sec_review` e `finops_review` (`SpecialistReview`) em paralelo no `Session.state`.
- `adr_synthesis_loop` produz `adr_draft` válido em `ADRDocument` com todo risco P0/P1 mitigado e citado (`INV-5`).
- Teste P2 com proposta incompleta comprova parada determinística em `max_iterations=3` (`INV-4`).

## Boundaries

- Non-goal: Gate HITL de publicação, endpoints FastAPI e suíte completa de CI/Docker (`E03`).
- Touch point: `SpecialistReview`, `ADRDocument` e `CriticVerdict` — fornecidos para `E03`; consome `ProposalSpec`, `PolicyContext` e `redact_pii_before_model` de `E01`.

## References

- parent — `_bmad-output/initiative-archguard-adk/initiative-archguard-adk.md`, section Capabilities
- prd — `_bmad-output/initiative-archguard-adk/prd-archguard-adk/prd-archguard-adk.md`, section Epic map (`E02`)
- companion — `_bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md`, section Capability map (`E02`)

## Notes

- Decision (2026-12-05): Skipped `prd-epic` and `arch-epic` for E02 because `prd-archguard-adk.md` and `arch-spine-archguard-adk.md` settle `parallel_review_squad` and `adr_synthesis_loop` contracts.
