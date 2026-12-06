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

## Code Review

### 2026-12-06

**Code review complete.** 2 `decision-needed`, 8 `patch`, 0 `defer`, 5 rejected.

- [x] [Review][Decision] `INV-5` gate does not cross-check cited sources against `policy_context` when retrieved sources exist — Resolved: Option 1 accepted (keep non-empty `sources` check in deterministic gate; semantic provenance stays in `quality_gate_critic` + `E03 adk eval`).
- [x] [Review][Decision] `INV-5` gate does not verify that specialist P0/P1 findings are preserved in `adr_draft` — Resolved: Option 1 accepted (keep finding-completeness check in `quality_gate_critic` + `E03 adk eval`).
- [x] [Review][Patch] `_TracedLoopAgent._run_async_impl` omits `proposal_spec` and `None` checks on required state keys [src/archguard/agent.py:275]
- [x] [Review][Patch] `_run_traced_stage` misses `BaseException` (`CancelledError`) error status and `events.aclose()` [src/archguard/agent.py:242]
- [x] [Review][Patch] `INV-5` gate overwriting `Session.state["critic_feedback"]` is not verified by tests [tests/test_adr_synthesis_loop.py:823]
- [x] [Review][Patch] PII redaction test in `tests/test_adr_synthesis_loop.py` omits `req.contents` inspection [tests/test_adr_synthesis_loop.py:803]
- [x] [Review][Patch] Missing edge-case tests for `_enforce_critic_grounding_and_escalation` [tests/test_adr_synthesis_loop.py:823]
- [x] [Review][Patch] `_ADR_WRITER_INSTRUCTION` does not explicitly instruct keeping `status="Proposed"` prior to HITL [src/archguard/agent.py:128]
- [x] [Review][Patch] `CriticVerdict` allows contradictory approval/rejection fields and asymmetric callback return [src/archguard/agent.py:215] — verified `types.Content` return on approval is required by ADK to emit `actions.escalate=True`.
- [x] [Review][Patch] `_enforce_critic_grounding_and_escalation` does not handle JSON string state payloads [src/archguard/agent.py:176]

#### Rejected
- **R7 (low):** `list[str]` fields accept whitespace strings — consistent with `SpecialistReview` in Story 2.1; enforcing `NonEmptyStr` on every list item could reject valid partial strings.
- **R8 (low):** OTel span omits loop outcome and iteration count — `E02-REQ-07` only requires stage latency without PII, matching `archguard.parallel_review`.
- **R11 (low):** Missing `root_agent` multi-cycle test — redundant with `test_adr_synthesis_loop.py` and `root_agent` composition test.
- **R12 (low):** Repeated test setup boilerplate — intentional explicitness matching `tests/test_parallel_review_squad.py`.
- **R16 (false):** `adk eval` suite and cross-check divergence — `adk eval` is scoped to `E03` per `AGENTS.md`, and provenance/consolidation are tracked in F1/F2.
