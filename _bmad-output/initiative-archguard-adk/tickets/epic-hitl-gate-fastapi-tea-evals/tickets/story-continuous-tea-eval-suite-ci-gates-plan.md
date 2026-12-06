---
title: 'Continuous TEA Eval Suite & CI Gates'
type: feature
ticket: '2'
created: '2026-12-06'
status: built
baseline_revision: '28c6a69c734f856b1c547bd087ac3e794ed3d1d1'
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

**Traces:** E03-REQ-04, E03-REQ-05, INV-1, INV-2, INV-4, INV-5, OKR-1, OKR-2, OKR-3, OKR-4

**Problem:** ArchGuard lacks synthetic `adk eval` golden datasets (`evals/`), automated evaluation threshold tests (`>= 0.85` response adherence and `tool_trajectory_avg_score >= 0.90`), and a CI pipeline enforcing `ruff`, `pytest` P0–P3 gates, and `adk eval` checks.

**Approach:** Export `agent` from `src/archguard/__init__.py` for `adk eval`, create synthetic `EvalSet` and `EvalConfig` files under `evals/`, add offline `AgentEvaluator` and P0–P3 gate verification in `tests/test_eval_suite.py`, and add `.github/workflows/ci.yml`.

## Boundaries & Constraints

**Always:** `INV-1` (zero real PII/tokens in `evals/` — synthetic payloads only); `INV-2` (zero unapproved ADR writes in P0 gate); `INV-4` (3-cycle loop cap); `INV-5` (P0/P1 grounding citations); preserve all existing E01/E02/3.1 runtime contracts.

**Never:** Do not commit API keys, `.env`, or real client data; do not modify `AGENTS.md` or unrelated runtime modules.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E03-REQ-04 / OKR-1 / OKR-2 | Golden `adk eval` evaluation | Synthetic `evals/archguard.evalset.json` + `evals/test_config.json` (`>= 0.85` response, `>= 0.90` trajectory) | `AgentEvaluator.evaluate_eval_set` passes all cases with offline deterministic `BaseLlm` | Fails test if score drops below threshold |
| E03-REQ-05 / OKR-3 / INV-1..5 | CI & P0–P3 regression gates | `.github/workflows/ci.yml` + `tests/test_eval_suite.py` | Runs `uv run ruff check .`, `uv run pytest -q`, and validates 0 PII leaks & 0 unapproved publishes | Non-zero exit blocks CI merge |

</frozen-after-approval>

## Code Map

- `src/archguard/__init__.py` -- Export `agent` submodule so `adk eval src/archguard ...` resolves `agent.root_agent`.
- `evals/test_config.json` -- ADK `EvalConfig` JSON setting `tool_trajectory_avg_score: 0.90` and `response_match_score: 0.85` (create).
- `evals/archguard.evalset.json` -- Synthetic `EvalSet` JSON covering intake RAG/MCP trajectory and audit/HITL golden cases (create).
- `tests/test_eval_suite.py` -- Offline `AgentEvaluator.evaluate_eval_set` test with fake `BaseLlm`, synthetic-only dataset guard, and CI workflow/threshold assertions (create).
- `.github/workflows/ci.yml` -- GitHub Actions CI workflow running `uv sync --frozen`, `uv run ruff check .`, `uv run pytest -q`, and optional live `adk eval` when `GOOGLE_API_KEY` secret is set (create).

## Tasks & Acceptance

**Execution:**
- [x] `src/archguard/__init__.py` -- Export `agent` submodule -- Enables `adk eval src/archguard` discovery of `agent.root_agent`.
- [x] `evals/test_config.json` & `evals/archguard.evalset.json` -- Create synthetic golden `EvalSet` and `EvalConfig` (`0.90` trajectory, `0.85` response) -- Satisfies `E03-REQ-04`, `OKR-1`, and `OKR-2`.
- [x] `tests/test_eval_suite.py` -- Verify `EvalSet`/`EvalConfig` thresholds offline via `AgentEvaluator.evaluate_eval_set` + fake `BaseLlm` and assert CI/P0–P3 gates -- Proves `E03-REQ-04` and `E03-REQ-05` offline.
- [x] `.github/workflows/ci.yml` -- Configure CI pipeline running `ruff`, `pytest`, and `adk eval` -- Satisfies `E03-REQ-05`.

**Acceptance Criteria:**
- E03-REQ-04 / OKR-1 / OKR-2: `evals/test_config.json` and `evals/archguard.evalset.json` validate with ADK `EvalConfig`/`EvalSet` schemas (`response_match_score >= 0.85`, `tool_trajectory_avg_score >= 0.90`) and pass `AgentEvaluator.evaluate_eval_set` offline.
- E03-REQ-05 / OKR-3 / OKR-4: `.github/workflows/ci.yml` runs `uv run ruff check .` and `uv run pytest -q` (confirming P0–P3 invariants with zero PII leakage and zero unapproved ADR writes).

## Implementation Notes

## Plan Change Log

## Review Triage Log

- Pass 1 (`quick`): 0 high, 2 medium, 1 low, 0 false, 0 maybe-false
  - `medium` | `patch` | `evals/archguard.evalset.json` & `.github/workflows/ci.yml`: Align `final_response` expectations with Portuguese agent instructions (`AGENTS.md`), and seed `POL-SEC-01` in ChromaDB before live `adk eval` in CI.
  - `medium` | `patch` | `tests/test_eval_suite.py`: Verify `INV-2` (0 unapproved `publish_adr_artifact` executions) directly during `test_offline_agent_evaluator_passes_golden_evalset`.
  - `low` | `patch` | `tests/test_eval_suite.py`: Remove duplicate `monkeypatch.setattr` for `get_embedding_function`.

## Design Notes

- Keep `evals/archguard.evalset.json` strictly synthetic and offline-testable by injecting `EvalConfig` + `EvalSet` into `AgentEvaluator.evaluate_eval_set` with a monkeypatched fake `BaseLlm` in `tests/test_eval_suite.py`, while `uv run adk eval src/archguard evals/archguard.evalset.json --config_file_path evals/test_config.json` works with live credentials in CI.

## Verification

**Commands:**
- `uv run ruff check .` -- expected: exit 0, zero lint errors
- `uv run pytest -q` -- expected: all E01, E02, 3.1, and 3.2 eval/CI tests pass

## Code Review

### 2026-12-06

**Code review complete.** 0 `decision-needed`, 6 `patch`, 0 `defer`, 3 rejected.

- [x] [Review][Patch] Eager `from archguard import agent` runs `build_root_agent()` on any `import archguard` [src/archguard/__init__.py:3]
- [x] [Review][Patch] Missing `permissions` and `concurrency` in `.github/workflows/ci.yml` [.github/workflows/ci.yml:1]
- [x] [Review][Patch] Missing `tool_trajectory_avg_score` failure test in `tests/test_eval_suite.py` [tests/test_eval_suite.py:663]
- [x] [Review][Patch] Incomplete structural assertions for `INV-5` and sub-agent counts in `test_ci_workflow_and_p0_p3_invariants` [tests/test_eval_suite.py:722]
- [x] [Review][Patch] Narrow credential regex in `test_evalset_is_strictly_synthetic_with_zero_pii_or_tokens` [tests/test_eval_suite.py:597]
- [x] [Review][Patch] Unused `captured_requests` spy in `_EvalFakeLlm` [tests/test_eval_suite.py:362]

#### Rejected
- **R2 (false):** Claimed `get_embedding_function` was unmocked in `test_offline_agent_evaluator_fails_when_below_threshold` — already mocked at `tests/test_eval_suite.py:672-675`.
- **R3 (low):** `_spy_publish_adr_artifact` default `tool_context=None` — unreachable in ADK tool execution.
- **R9 (false):** CI `POL-SEC-01` seeding and `INV-1`/`INV-4`/`INV-5` coverage — intentional degraded-MCP eval case and `pytest` P0–P3 suite coverage per `E03-REQ-05`.
