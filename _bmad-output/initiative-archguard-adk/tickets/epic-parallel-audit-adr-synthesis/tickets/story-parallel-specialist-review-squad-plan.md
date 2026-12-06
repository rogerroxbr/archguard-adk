---
title: 'Parallel Specialist Review Squad'
type: feature
ticket: '1'
created: '2026-12-06'
status: built
baseline_revision: 'd8304f2d8a848e4ec210bb099e5e464f0b95a0c7'
route: full
route_source: auto
risk: medium
review: quick
review_source: pinned
lenses_ran:
  - quick
review_loop_iteration: 0
context:
  - AGENTS.md
  - _bmad-output/initiative-archguard-adk/arch-spine-archguard-adk/arch-spine-archguard-adk.md
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** E02-REQ-01, E02-REQ-02, E02-REQ-03, E02-REQ-07, INV-1, INV-3, OKR-1, OKR-4

**Problem:** After intake populates `proposal_spec` and `policy_context`, `archguard_orchestrator` stops without executing parallel architecture, security/LGPD, and FinOps specialist reviews.

**Approach:** Define `ReviewFinding` and `SpecialistReview` Pydantic schemas, build `parallel_review_squad` (`ParallelAgent`) with `architecture_reviewer`, `security_compliance_reviewer`, and `finops_reviewer` wired to `redact_pii_before_model` and OpenTelemetry stage timing, compose it into `root_agent` (`SequentialAgent`), and verify all behavior offline.

## Boundaries & Constraints

**Always:** `INV-1` (`redact_pii_before_model` attached to every specialist `LlmAgent`); `INV-3` (`archguard_orchestrator` composes `ParallelAgent` inside `SequentialAgent` rather than free LLM routing); preserve `ProposalSpec`, `PolicyContext`, and `E01` intake behavior.

**Never:** Do not implement `adr_synthesis_loop` (`adr_writer` / `quality_gate_critic`, `2.2`) or HITL gate / FastAPI endpoints (`E03`); never hardcode model IDs or log unredacted proposal text in OTel spans.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E02-REQ-01 / E02-REQ-02 | Parallel specialist audit | Valid `proposal_spec` and `policy_context` in `Session.state` | `arch_review`, `sec_review`, and `finops_review` populated as valid `SpecialistReview` dicts | Pydantic validation error if specialist output malformed |
| E02-REQ-03 / INV-1 | Residual PII protection | `proposal_spec` containing synthetic CPF, API key, Bearer token, email | `redact_pii_before_model` masks all PII before each specialist model call | Deterministic masking; zero leaks |
| E02-REQ-07 / OKR-4 | Stage latency tracing | `parallel_review_squad` completes | OTel span `archguard.parallel_review` records `archguard.duration_ms` without PII | `record_exception=False`; no-ops cleanly if unconfigured |

</frozen-after-approval>

## Code Map

- `src/archguard/schemas.py` -- Add `ReviewFinding` (`P0`–`P3`) and `SpecialistReview` Pydantic v2 models (`AD-3`) (modify).
- `src/archguard/agent.py` -- Add `build_parallel_review_squad` (`ParallelAgent` with 3 specialists, capability-tier models from `ArchGuardSettings`, `redact_pii_before_model`, OTel callbacks) and compose into `build_root_agent` / `root_agent` (modify).
- `tests/test_parallel_review_squad.py` -- Unit and integration tests covering specialist structure, tier routing, concurrent `Session.state` outputs, PII redaction, and OTel span safety (create).

## Tasks & Acceptance

**Execution:**
- [x] `src/archguard/schemas.py` -- Add `ReviewFinding` and `SpecialistReview` Pydantic contracts -- Provides typed specialist output schemas for `E02` and `E03`.
- [x] `src/archguard/agent.py` -- Implement `build_parallel_review_squad`, OTel stage callbacks, and wire into `build_root_agent` / `root_agent` -- Satisfies `E02-REQ-01`, `E02-REQ-02`, `E02-REQ-03`, `E02-REQ-07`, `INV-1`, and `INV-3`.
- [x] `tests/test_parallel_review_squad.py` -- Test `ParallelAgent` composition, capability-tier models, concurrent `Session.state` writes, PII redaction, and OTel span attributes/events -- Proves all ACs offline.

**Acceptance Criteria:**
- E02-REQ-01 / E02-REQ-02: WHEN `proposal_spec` is available, `parallel_review_squad` shall run `architecture_reviewer`, `security_compliance_reviewer`, and `finops_reviewer` concurrently and write validated `SpecialistReview` values to `arch_review`, `sec_review`, and `finops_review`.
- E02-REQ-03 / INV-1: Every specialist `LlmAgent` shall attach `redact_pii_before_model` and mask residual PII before any model request.
- E02-REQ-07 / OKR-4: WHEN `parallel_review_squad` completes, OpenTelemetry shall record `archguard.duration_ms` without unredacted proposal text in attributes or events.

## Implementation Notes

## Plan Change Log

## Review Triage Log

- Pass 1 (`quick`): 0 high, 2 medium, 0 low, 0 false, 0 maybe-false
  - `medium` | `patch` | `src/archguard/agent.py`: `_ACTIVE_PARALLEL_SPANS` leaks spans when a specialist raises an exception before `after_agent_callback` runs; replace with a `ParallelAgent` subclass wrapping `_run_async_impl` in `start_as_current_span(..., record_exception=False)` + `try/finally`.
  - `medium` | `patch` | `src/archguard/runner.py`: `run_intake` with `agent=None` delegates to `build_root_agent` instead of `build_intake_agent`, running `parallel_review_squad` inside `archguard.intake` and breaking `E01` intake-only preservation.

## Design Notes

- Use `{policy_context?}` in specialist instructions so ADK does not raise if `policy_context` is absent in isolated unit tests, while still injecting it when `E01` populated it.
- Keep `build_root_agent` accepting optional `model` (used for all agents in single-fake-LLM tests) as well as optional `model_fast` / `model_reasoning` overrides.

## Verification

**Commands:**
- `uv run ruff check .` -- expected: exit 0, zero lint errors
- `uv run pytest -q` -- expected: all E01 and Story 2.1 tests pass


## Code Review

### 2026-12-06 (PR #3)
**Code review complete.** 0 `decision-needed`, 5 `patch`, 0 `defer`, 5 rejected.

- [x] [Review][Patch] Use `start_span` + `StatusCode.ERROR` in `_TracedParallelAgent` (no `contextvars` across `yield`) and require `proposal_spec` in `Session.state` [src/archguard/agent.py:129]
- [x] [Review][Patch] Deduplicate `_strip_required_text` into `NonEmptyStr` and constrain `SpecialistReview.specialist` to `SpecialistDomain` [src/archguard/schemas.py:8]
- [x] [Review][Patch] Deduplicate `root_agent` via `build_root_agent()`, extract `_specialist_instruction()`, and validate `tier` in `_resolve_model` [src/archguard/agent.py:39]
- [x] [Review][Patch] Assert PII redaction on `system_instruction`, error span `StatusCode.ERROR`, missing `proposal_spec`, and invalid `SpecialistDomain` [tests/test_parallel_review_squad.py:130]
