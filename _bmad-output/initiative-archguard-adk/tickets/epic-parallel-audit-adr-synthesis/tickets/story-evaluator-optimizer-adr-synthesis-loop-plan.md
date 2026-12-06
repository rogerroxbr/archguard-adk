---
title: 'Evaluator-Optimizer ADR Synthesis Loop'
type: feature
ticket: '2'
created: '2026-12-06'
status: built
baseline_revision: 'fe560c60b3496d8a30c1db0653cb5cd1bae44c61'
route: full
route_source: auto
risk: medium
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
context:
  - AGENTS.md
  - _bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** E02-REQ-04, E02-REQ-05, E02-REQ-06, E02-REQ-07, INV-3, INV-4, INV-5, OKR-1, OKR-2, OKR-4

**Problem:** After `parallel_review_squad` writes `arch_review`, `sec_review`, and `finops_review`, `archguard_orchestrator` has no synthesis loop to consolidate them into a grounded `ADRDocument` with bounded critic refinement.

**Approach:** Define `ADRDocument` and `CriticVerdict` Pydantic schemas, build `adr_synthesis_loop` (`LoopAgent` with `max_iterations=3`) pairing `adr_writer` (`model_reasoning`) and `quality_gate_critic` (`model_fast`) with deterministic `INV-5` P0/P1 grounding enforcement and OpenTelemetry stage timing, compose it into `root_agent`, and verify offline.

## Boundaries & Constraints

**Always:** `INV-1` (`redact_pii_before_model` attached to `adr_writer` and `quality_gate_critic`); `INV-3` (`LoopAgent` inside `SequentialAgent`); `INV-4` (`max_iterations=3` deterministic stop); `INV-5` (every P0/P1 risk in `adr_draft` cites a concrete mitigation and retrieved source).

**Never:** Do not implement `publish_adr_artifact`, `require_architect_approval` HITL gate, or FastAPI endpoints (`E03`); never hardcode model IDs or log unredacted proposal/ADR text in OTel spans.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E02-REQ-04 / E02-REQ-05 / INV-5 | Complete reviews & grounded ADR | Valid `arch_review`, `sec_review`, `finops_review`, and `policy_context` | `adr_draft` validates as `ADRDocument` with P0/P1 mitigations & sources; critic approves and escalates | Blocks escalation if P0/P1 lacks mitigation or source |
| E02-REQ-06 / INV-4 | Repeated critic rejections (P2) | Incomplete proposal causing `quality_gate_critic` to reject every cycle | `adr_synthesis_loop` terminates deterministically at `max_iterations=3` without timeout | Preserves latest `adr_draft` and `critic_feedback` |
| E02-REQ-07 / OKR-4 | Stage latency tracing | `adr_synthesis_loop` completes or errors | OTel span `archguard.adr_synthesis` records `archguard.duration_ms` without PII | `record_exception=False`; marks `StatusCode.ERROR` on failure |

</frozen-after-approval>

## Code Map

- `src/archguard/schemas.py` -- Add `ADRDocument` and `CriticVerdict` Pydantic v2 models using `NonEmptyStr` (`AD-3`) (modify).
- `src/archguard/agent.py` -- Extract shared `_run_traced_stage` helper for `_TracedParallelAgent` and `_TracedLoopAgent`, add `build_adr_synthesis_loop` (`adr_writer` + `quality_gate_critic`, `max_iterations=3`, deterministic `INV-5` gate), and wire into `build_root_agent` / `root_agent` (modify).
- `tests/test_adr_synthesis_loop.py` -- Unit and integration tests covering `ADRDocument`/`CriticVerdict`, `LoopAgent` wiring, grounded approval + escalation, `max_iterations=3` bounded termination, `INV-5` gate enforcement, and OTel span safety (create).

## Tasks & Acceptance

**Execution:**
- [x] `src/archguard/schemas.py` -- Add `ADRDocument` and `CriticVerdict` Pydantic contracts -- Provides typed ADR and critic state contracts for `E02` and `E03`.
- [x] `src/archguard/agent.py` -- Implement `build_adr_synthesis_loop`, deterministic `INV-5` critic gate, shared `_run_traced_stage` OTel helper, and wire into `build_root_agent` / `root_agent` -- Satisfies `E02-REQ-04`, `E02-REQ-05`, `E02-REQ-06`, `E02-REQ-07`, `INV-3`, `INV-4`, and `INV-5`.
- [x] `tests/test_adr_synthesis_loop.py` -- Test `ADRDocument` synthesis, critic approval/escalation, 3-iteration cap, `INV-5` P0/P1 grounding gate, and OTel span attributes/events -- Proves all ACs offline.

**Acceptance Criteria:**
- E02-REQ-04 / OKR-1: WHEN specialist reviews finish, `adr_writer` shall consolidate findings into `Session.state["adr_draft"]` as a valid `ADRDocument`.
- E02-REQ-05 / INV-5 / OKR-2: `quality_gate_critic` shall verify that every P0 and P1 risk in `adr_draft` cites a concrete mitigation and retrieved source before escalating.
- E02-REQ-06 / INV-4: IF `quality_gate_critic` rejects `adr_draft` across 3 cycles, THEN `adr_synthesis_loop` shall terminate at `max_iterations=3`.
- E02-REQ-07 / OKR-4: WHEN `adr_synthesis_loop` completes, OpenTelemetry shall record `archguard.duration_ms` without PII in attributes or events.

## Implementation Notes

## Plan Change Log

## Review Triage Log

- `[quick]` (low) `src/archguard/agent.py`: Replaced `json.dumps(verdict.model_dump())` with `verdict.model_dump_json()` in `_enforce_critic_grounding_and_escalation` and removed unused `import json` — patched and re-verified (`uv run ruff check .` + `uv run pytest -q`: 43 passed).

## Design Notes

- Use `{critic_feedback?}` and `{policy_context?}` in `adr_writer` instruction so the first loop iteration runs cleanly before `critic_feedback` exists.
- Share `_run_traced_stage` between `_TracedParallelAgent` and `_TracedLoopAgent` so stage tracing is never duplicated.

## Verification

**Commands:**
- `uv run ruff check .` -- expected: exit 0, zero lint errors
- `uv run pytest -q` -- expected: all E01, Story 2.1, and Story 2.2 tests pass
