---
epic: epic-parallel-audit-adr-synthesis
date: 2026-12-06
verdict: accepted
criteria: declared
headless: false
---

# Retrospective — Parallel Audit & ADR Synthesis (`epic-parallel-audit-adr-synthesis`)

## Epic summary

- **Epic:** [epic-parallel-audit-adr-synthesis.md](./epic-parallel-audit-adr-synthesis.md) (`Parallel Audit & ADR Synthesis`, `refined: true`)
- **Tickets:**
  - `2.1` — [story-parallel-specialist-review-squad.md](./tickets/story-parallel-specialist-review-squad.md) (`status: done`, `state: done`) · Plan: [story-parallel-specialist-review-squad-plan.md](./tickets/story-parallel-specialist-review-squad-plan.md) · Range: `d8304f2d8a848e4ec210bb099e5e464f0b95a0c7..fe560c60b3496d8a30c1db0653cb5cd1bae44c61` (commits `31cb643`, `fe560c6`)
  - `2.2` — [story-evaluator-optimizer-adr-synthesis-loop.md](./tickets/story-evaluator-optimizer-adr-synthesis-loop.md) (`status: done`, `state: done`) · Plan: [story-evaluator-optimizer-adr-synthesis-loop-plan.md](./tickets/story-evaluator-optimizer-adr-synthesis-loop-plan.md) · Range: `fe560c60b3496d8a30c1db0653cb5cd1bae44c61..f1004d00a62b772aac0fa29f6918db65180f07d6` (commits `eede09e`, `a4dedf0`, `0ca6ab6`, `f1004d0`)
- **Unfinished tickets (`pending_tickets`):** None (both `2.1` and `2.2` are `done`).
- **Traceability (`tickets.py trace`):** `clean: true` — all 7 epic requirements (`E02-REQ-01`–`E02-REQ-07`), invariants (`INV-1`, `INV-3`, `INV-4`, `INV-5`), and OKR mappings (`OKR-1`, `OKR-2`, `OKR-4`) covered with zero uncovered IDs or missing plan/context links.
- **Evidence inventory:**
  - Available: epic file, both story files, both plan files (with Review Triage Logs and Code Review logs), `git_evidence.py` metrics across `d8304f2..HEAD`, `epic-core-intake-guardrails-rag-retrospective.md` (previous retro), and live `ruff` / `pytest` runs.
  - Missing: standalone session transcript export (interactive session only; process-lesson analysis narrowed accordingly).

## Findings

- **Boundary & pattern divergence (`_TracedParallelAgent` vs `_TracedLoopAgent` state guards):** `_TracedParallelAgent._run_async_impl` ([agent.py:267](../../../../src/archguard/agent.py#L267)) checks `"proposal_spec" not in ctx.session.state` (permitting `None`), whereas `_TracedLoopAgent._run_async_impl` ([agent.py:285-290](../../../../src/archguard/agent.py#L285-L290)) checks `ctx.session.state.get(required_key) is None` for `("proposal_spec", "arch_review", "sec_review", "finops_review")`.
  - *Disposition:* **Fix now / Track for E03** (unify via `is None` check or shared `_require_state_keys` helper).
- **Spec-to-implementation reconciliation (`E02-REQ-05` / `INV-5` semantic grounding vs deterministic gate):** `_find_ungrounded_p0_p1_risks` ([agent.py:154-166](../../../../src/archguard/agent.py#L154-L166)) deterministically checks non-empty `mitigation` and `sources` on P0/P1 risks, while semantic cross-checking against `Session.state["policy_context"]` and verifying that all specialist P0/P1 findings are preserved in `adr_draft.risks` are delegated to `_QUALITY_GATE_CRITIC_INSTRUCTION` (explicitly accepted in [story-evaluator-optimizer-adr-synthesis-loop-plan.md](./tickets/story-evaluator-optimizer-adr-synthesis-loop-plan.md) during PR #4 review).
  - *Disposition:* **Accept as-is** for `E02` and verify quantitatively via `adk eval` in `E03` (`3.2`).
- **File size growth (`src/archguard/agent.py`):** `agent.py` grew by `+365` net lines (`+405/-40` across non-merge commits in `d8304f2..HEAD`), reaching `467` lines as it now combines agent builders, OTel stage wrappers, and the `INV-5` deterministic gate. [schemas.py](../../../../src/archguard/schemas.py) grew to `214` lines (`+155` net) and remains cleanly structured.
  - *Disposition:* **Defer** modularization check to `E03` (`3.1`/`3.2`) if HITL/API additions push `agent.py` further.
- **Cross-epic duplication / OTel divergence (`runner.py` vs `agent.py`):** `_run_traced_stage` ([agent.py:234-260](../../../../src/archguard/agent.py#L234-L260)) shares OTel stage tracing cleanly between `_TracedParallelAgent` and `_TracedLoopAgent` (catching `BaseException`, setting `StatusCode.ERROR`, closing `events`), while `run_intake` ([runner.py:94-109](../../../../src/archguard/runner.py#L94-L109)) uses `start_as_current_span` without `StatusCode.ERROR`.
  - *Disposition:* **Defer** to `E03` (`3.2`), aligned with Epic 1's deferred `adk eval` OTel item.
- **Verification scope (`OKR-1`, `OKR-2`, `OKR-4` offline doubles):** All 45 tests execute offline with fake `BaseLlm`s (`_RoutingFakeLlm`, `_LoopFakeLlm`), `tmp_path` SQLite sessions, and `InMemorySpanExporter`. Live-LLM `adk eval` golden dataset scores (`>= 85%` / `>= 95%`) and live latency (`<= 45 s`) are instrumented but not measured in `E02`.
  - *Disposition:* **Accept as-is** for `E02` (planned for `E03` Story `3.2`).
- **Architecture & shared helpers check:** Dependency layering remains strictly acyclic (`config` / `schemas` / `callbacks` → `tools` → `agent` → `runner`). `NonEmptyStr`, `_resolve_model`, and `_run_traced_stage` eliminate intra-epic duplication across `2.1` and `2.2`.
  - *Disposition:* **Checked and clean.**

## Behavior verification

- Ran `uv run ruff check .` -> `All checks passed!` (exit code 0).
- Ran `uv run pytest -q` -> `45 passed, 6 warnings in 6.29s` (covering parallel execution of `architecture_reviewer`, `security_compliance_reviewer`, `finops_reviewer`; typed `SpecialistReview`, `ADRDocument`, and `CriticVerdict` contracts; `redact_pii_before_model` across `system_instruction` and `contents`; deterministic `INV-5` gate blocking ungrounded P0/P1 escalation; `max_iterations=3` termination on repeated rejections; and PII-free OTel `archguard.parallel_review` / `archguard.adr_synthesis` spans).
- Note: ADK `SequentialAgent`, `ParallelAgent`, and `LoopAgent` emit expected `DeprecationWarning`s in `google-adk==2.16.0` (accepted per `INV-3` / `AD-1`).

## Previous-retro follow-through

From [epic-core-intake-guardrails-rag-retrospective.md](../epic-core-intake-guardrails-rag/epic-core-intake-guardrails-rag-retrospective.md):
1. **Refresh `AGENTS.md` (`bmad-project-context`)** (*Owner: User / `bmad-project-context`*) — **Landed**: [AGENTS.md](../../../../AGENTS.md) was refreshed against `1cbf2d7` with `uv run ruff check .` and `uv run pytest -q` under `## Running and verifying`.
2. **Evaluate agent-level OTel callback for `adk eval`** (*Owner: `E03` (`3.2`)*) — **Still pending (scheduled for `E03` `3.2`)**: `intake_and_research_agent` OTel span remains in `run_intake` ([runner.py:94-109](../../../../src/archguard/runner.py#L94-L109)).

## Action items

1. **Unify `_TracedParallelAgent` state guard with `_TracedLoopAgent`:** Update `_TracedParallelAgent._run_async_impl` ([agent.py:267](../../../../src/archguard/agent.py#L267)) to reject `None` (`ctx.session.state.get("proposal_spec") is None`) or share a `_require_state_keys` helper during `E03` (`3.1`). *Owner: `E03` (`3.1`) (proposed).*
2. **Execute `adk eval` golden dataset & quantitative `OKR-1`/`OKR-2`/`OKR-4` gates:** Verify semantic `policy_context` provenance, specialist finding preservation, and agent-level `intake` OTel callback in `E03` (`3.2`). *Owner: `E03` (`3.2`) (proposed).*
3. **Monitor `agent.py` size during `E03`:** If HITL/API integration adds substantial code to [agent.py](../../../../src/archguard/agent.py) (`467` lines), extract OTel stage wrappers and/or the `INV-5` gate into dedicated modules. *Owner: `E03` (`3.1`/`3.2`) (proposed).*

## Decision records

No new standalone `adr-*.md` records were required: `AD-1` through `AD-5` in [arch-spine-archguard-adk.md](../../arch-spine-archguard-adk/arch-spine-archguard-adk.md) already govern deterministic ADK orchestration (`SequentialAgent`, `ParallelAgent`, `LoopAgent`), typed `Session.state` contracts, and capability-tier model routing (`MODEL_FAST` / `MODEL_REASONING`).

## Acceptance verdict

- **Verdict:** `accepted` (`criteria: declared`)
- **Evidence:** Both stories (`2.1` and `2.2`) are `status: done` / `state: done` (`pending_tickets` empty), `tickets.py trace` is `clean: true`, `uv run ruff check .` passes with zero errors, and `uv run pytest -q` passes all 45 tests covering `E02-REQ-01`–`E02-REQ-07`, `INV-1`, `INV-3`, `INV-4`, and `INV-5`.

## Open questions

- None blocking `E02` acceptance. Closing `epic-parallel-audit-adr-synthesis` (`status: done` to unlock `E03`) awaits user confirmation with Sofia (`bmad-agent-po`).
