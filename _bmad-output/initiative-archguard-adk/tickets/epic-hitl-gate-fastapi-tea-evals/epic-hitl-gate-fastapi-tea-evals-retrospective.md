---
epic: epic-hitl-gate-fastapi-tea-evals
date: 2026-12-06
verdict: accepted
criteria: declared
headless: false
---

# Retrospective — HITL Gate, FastAPI & TEA Evals (`epic-hitl-gate-fastapi-tea-evals`)

## Epic summary

- **Epic:** [epic-hitl-gate-fastapi-tea-evals.md](./epic-hitl-gate-fastapi-tea-evals.md) (`HITL Gate, FastAPI & TEA Evals`, `refined: true`)
- **Tickets:**
  - `3.1` — [story-hitl-approval-gate-fastapi-streaming-api.md](./tickets/story-hitl-approval-gate-fastapi-streaming-api.md) (`status: done`, `state: done`) · Plan: [story-hitl-approval-gate-fastapi-streaming-api-plan.md](./tickets/story-hitl-approval-gate-fastapi-streaming-api-plan.md) · Range: `3fc4832d8a848e4ec210bb099e5e464f0b95a0c7..28c6a69c734f856b1c547bd087ac3e794ed3d1d1` (commits `c0a9dff`, `f31f75e`, `fa03538`, `28c6a69`)
  - `3.2` — [story-continuous-tea-eval-suite-ci-gates.md](./tickets/story-continuous-tea-eval-suite-ci-gates.md) (`status: done`, `state: done`) · Plan: [story-continuous-tea-eval-suite-ci-gates-plan.md](./tickets/story-continuous-tea-eval-suite-ci-gates-plan.md) · Range: `28c6a69c734f856b1c547bd087ac3e794ed3d1d1..989f4bae0c6fe549f8b2019c180c44753586ffd5` (commits `cd57d1a`, `60c0c8f`, `e2a723f`, `989f4ba`)
- **Unfinished tickets (`pending_tickets`):** None (both `3.1` and `3.2` are `done`; all `6/6` initiative stories are `done`).
- **Traceability (`tickets.py trace`):** `clean: true` — all 5 epic requirements (`E03-REQ-01`–`E03-REQ-05`), invariants (`INV-1`–`INV-5`), and OKR mappings (`OKR-1`–`OKR-4`) covered with zero uncovered IDs or missing plan/context links.
- **Evidence inventory:**
  - Available: epic file, both story files, both plan files (with Review Triage Logs and Code Review logs), `git_evidence.py` metrics across `3fc4832..HEAD`, `epic-parallel-audit-adr-synthesis-retrospective.md` (previous retro), and live `ruff` / `pytest` runs.
  - Missing: standalone session transcript export (interactive session only; process-lesson analysis narrowed accordingly), local Docker daemon (`docker build` not run locally), and live `GOOGLE_API_KEY` (`adk eval` live Gemini execution gated in `.github/workflows/ci.yml`).

## Findings

- **Architecture & modularization (`src/archguard/`):** `agent.py` grew by only `+41` net lines (`508` lines total) in `E03` because HITL gating ([hitl_gate.py](../../../../src/archguard/callbacks/hitl_gate.py)), artifact publishing ([adr_publisher.py](../../../../src/archguard/tools/adr_publisher.py)), and FastAPI/SSE endpoints ([app.py](../../../../src/archguard/api/app.py), `511` lines) were separated cleanly with unidirectional dependencies (`api -> runner -> agent -> callbacks & tools -> config & schemas`).
  - *Disposition:* **Checked and clean.**
- **Duplication & shared contracts (`validate_state_model`):** `validate_state_model` was promoted from `agent.py` into [schemas.py](../../../../src/archguard/schemas.py) and reused across `agent.py`, `adr_publisher.py`, and `api/app.py`.
  - *Disposition:* **Checked and clean.**
- **Verification scope (`Dockerfile` & live `adk eval`):** All 60 tests run offline (`TestClient`, `tmp_path` SQLite + `FileArtifactService`, fake `BaseLlm`s, and `AgentEvaluator.evaluate_eval_set`). `docker build -t archguard-adk:test .` was not executed locally (no Docker daemon running), and live `uv run adk eval` in [ci.yml](../../../../.github/workflows/ci.yml) is conditional on `secrets.GOOGLE_API_KEY != ''`.
  - *Disposition:* **Accept as-is** for `E03` offline baseline; run `docker build` and set `GOOGLE_API_KEY` secret in GitHub Actions to exercise live evaluations.
- **Documentation sync (`AGENTS.md`):** [AGENTS.md](../../../../AGENTS.md) still carries `TODO (E03): add adk eval suite` under `## Running and verifying` even though `evals/` and `tests/test_eval_suite.py` are now merged on `main`.
  - *Disposition:* **Fix now** (refresh `AGENTS.md` via `bmad-project-context` as an immediate post-epic housekeeping item).

## Behavior verification

- Ran `uv run ruff check .` -> `All checks passed!` (exit code 0).
- Ran `uv run pytest -q` -> `60 passed, 16 warnings in 13.46s` (covering `INV-2` HITL blocking with zero artifact writes, `POST /sessions` SSE streaming + `404`/`409`/`422`/`502` error envelopes, `POST /sessions/{id}/approve` + `FileArtifactService` version increments `0 -> 1`, `AgentEvaluator.evaluate_eval_set` `0.90`/`0.85` thresholds, synthetic-only `evals/` guard, and `INV-1`/`INV-2`/`INV-4`/`INV-5` gates).

## Previous-retro follow-through

From [epic-parallel-audit-adr-synthesis-retrospective.md](../epic-parallel-audit-adr-synthesis/epic-parallel-audit-adr-synthesis-retrospective.md):
1. **Unify `_TracedParallelAgent` state guard with `_TracedLoopAgent`** (*Owner: `E03` (`3.1`)*) — **No evidence found (still pending)**: `_TracedParallelAgent._run_async_impl` in [agent.py](../../../../src/archguard/agent.py) still uses `"proposal_spec" not in ctx.session.state`.
2. **Execute `adk eval` golden dataset & quantitative `OKR-1`/`OKR-2`/`OKR-4` gates** (*Owner: `E03` (`3.2`)*) — **Landed**: [evals/archguard.evalset.json](../../../../evals/archguard.evalset.json), [evals/test_config.json](../../../../evals/test_config.json), [tests/test_eval_suite.py](../../../../tests/test_eval_suite.py), and [.github/workflows/ci.yml](../../../../.github/workflows/ci.yml) (`PR #6`).
3. **Monitor `agent.py` size during `E03`** (*Owner: `E03` (`3.1`/`3.2`)*) — **Landed**: `hitl_gate.py`, `adr_publisher.py`, and `api/app.py` were created as separate modules, keeping `agent.py` at `508` lines.

## Action items

1. **Refresh `AGENTS.md` (`bmad-project-context`):** Remove `TODO (E03): add adk eval suite` and document `src/archguard/api/app.py`, `evals/`, `Dockerfile`, and `.github/workflows/ci.yml`. *Owner: User / `bmad-project-context` (proposed).*
2. **Verify `docker build` & `GOOGLE_API_KEY` CI secret:** Run `docker build -t archguard-adk:test .` in an environment with Docker and configure `secrets.GOOGLE_API_KEY` in GitHub Actions to run live `adk eval`. *Owner: User / DevOps (proposed).*

## Decision records

No new standalone `adr-*.md` records were required: `AD-2` (`DatabaseSessionService` + `ArtifactService`) and `AD-6` (HITL REST resume via `POST /sessions/{id}/approve`) in [arch-spine-archguard-adk.md](../../arch-spine-archguard-adk/arch-spine-archguard-adk.md) already govern `E03`.

## Acceptance verdict

- **Verdict:** `accepted` (`criteria: declared`)
- **Evidence:** Both stories (`3.1` and `3.2`) are `status: done` / `state: done` (`pending_tickets` empty), `tickets.py trace` is `clean: true`, `uv run ruff check .` passes with zero errors, and `uv run pytest -q` passes all 60 tests covering `E03-REQ-01`–`E03-REQ-05` and `INV-1`–`INV-5`.

## Open questions

- None blocking `E03` acceptance. Closing `epic-hitl-gate-fastapi-tea-evals` (`status: done`) awaits user confirmation.
