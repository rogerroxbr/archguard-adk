---
title: 'HITL Approval Gate & FastAPI Streaming API'
type: feature
ticket: '1'
created: '2026-12-06'
status: built
baseline_revision: '3fc4832d8a848e4ec210bb099e5e464f0b95a0c7'
route: full
route_source: auto
risk: high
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

**Traces:** E03-REQ-01, E03-REQ-02, E03-REQ-03, INV-1, INV-2, INV-3, OKR-1, OKR-4

**Problem:** After `adr_synthesis_loop` produces `adr_draft`, ArchGuard has no human-in-the-loop (HITL) tool gate (`require_architect_approval`), no versioned ADR publisher (`publish_adr_artifact` + `ArtifactService`), no FastAPI/SSE endpoints (`POST /sessions/{id}/approve`), and no `Dockerfile` to run the service.

**Approach:** Implement deterministic `require_architect_approval` (`before_tool_callback`) and `publish_adr_artifact` (`ArtifactService`), wire `adr_publisher` and `create_artifact_service` into `agent.py`/`runner.py`, expose FastAPI audit submission, SSE streaming, and `POST /sessions/{id}/approve` in `src/archguard/api/app.py`, add a `Dockerfile`, and verify offline.

## Boundaries & Constraints

**Always:** `INV-1` (`redact_pii_before_model` attached to every `LlmAgent` including `adr_publisher`); `INV-2` (`require_architect_approval` blocks `publish_adr_artifact` whenever `tool_context.state["hitl_approved"] is not True`); `INV-3` (deterministic `SequentialAgent` composition); preserve `DatabaseSessionService` (`E01`) and `ADRDocument` contracts (`E02`).

**Never:** Do not implement `adk eval` golden datasets or GitHub Actions CI workflows (`3.2 — Continuous TEA Eval Suite & CI Gates`); never auto-approve `hitl_approved` or bypass `require_architect_approval`.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E03-REQ-01 / INV-2 | Unapproved publish attempt | `publish_adr_artifact` called with `hitl_approved` missing or `False` | `require_architect_approval` blocks tool execution and sets `session_status="awaiting_hitl"` | Returns structured blocked payload; zero artifact writes |
| E03-REQ-02 / OKR-1 | REST approval & publish | `POST /sessions/{id}/approve` on session with `adr_draft` | Sets `hitl_approved=True`, saves versioned ADR via `ArtifactService`, sets `session_status="completed"` | `404` JSON envelope if session missing; `409` if `adr_draft` missing |
| E03-REQ-03 / OKR-4 | Audit submission & SSE stream | `POST /sessions` with valid proposal text | Streams SSE stage events (`text/event-stream`) backed by `DatabaseSessionService` | `422` JSON envelope on blank/invalid proposal |

</frozen-after-approval>

## Code Map

- `pyproject.toml` -- Add `fastapi>=0.165.1`, `uvicorn>=0.30.0`, and `httpx>=0.27.0` (dev) dependencies.
- `src/archguard/config.py` -- Add `artifact_dir: str` setting (default `./.archguard_artifacts`) to `ArchGuardSettings`.
- `src/archguard/callbacks/hitl_gate.py` -- Implement `require_architect_approval` (`before_tool_callback`) enforcing `INV-2` (create).
- `src/archguard/tools/adr_publisher.py` -- Implement async `publish_adr_artifact` tool saving versioned ADR artifact via `ToolContext.save_artifact` (create).
- `src/archguard/runner.py` -- Add `create_artifact_service` (`FileArtifactService`) and wire `artifact_service` into `create_runner`.
- `src/archguard/agent.py` -- Add `build_adr_publisher_agent` (`LlmAgent` with `redact_pii_before_model`, `require_architect_approval`, `publish_adr_artifact`) and compose into `build_root_agent` / `root_agent`.
- `src/archguard/api/app.py` -- Implement `create_app` FastAPI factory (`GET /health`, `POST /sessions` SSE/JSON, `GET /sessions/{id}`, `POST /sessions/{id}/approve`, standardized error envelope `{code, message, session_id, details}`) and module `app` (create).
- `Dockerfile` -- Multi-stage/slim Python `3.13` image with `uv`, exposing port `8000` for `uvicorn archguard.api.app:app` (create).
- `tests/test_hitl_and_api.py` -- Offline P0/P1 tests for HITL blocking, REST approval + `ArtifactService` versioning, SSE streaming, error envelopes, and PII redaction (create).

## Tasks & Acceptance

**Execution:**
- [x] `pyproject.toml` & `src/archguard/config.py` -- Declare FastAPI/Uvicorn/httpx deps and `artifact_dir` setting -- Enables API server, `TestClient`, and local `FileArtifactService`.
- [x] `src/archguard/callbacks/hitl_gate.py` & `src/archguard/tools/adr_publisher.py` -- Implement `require_architect_approval` (`INV-2`) and `publish_adr_artifact` -- Satisfies `E03-REQ-01` and `E03-REQ-02`.
- [x] `src/archguard/runner.py` & `src/archguard/agent.py` -- Add `create_artifact_service`, `build_adr_publisher_agent`, and wire into `build_root_agent` / `root_agent` -- Integrates HITL publish stage cleanly.
- [x] `src/archguard/api/app.py` & `Dockerfile` -- Build FastAPI SSE + HITL REST endpoints and container image definition -- Satisfies `E03-REQ-02` and `E03-REQ-03`.
- [x] `tests/test_hitl_and_api.py` & `tests/test_parallel_review_squad.py` -- Verify HITL block, REST approve + artifact versioning, SSE streaming, and update `root_agent` sub-agent assertions -- Proves all ACs offline.

**Acceptance Criteria:**
- E03-REQ-01 / INV-2: IF `tool_context.state["hitl_approved"]` is not `True`, THEN `require_architect_approval` shall block `publish_adr_artifact` and mark the session `awaiting_hitl`.
- E03-REQ-02 / OKR-1: WHEN `POST /sessions/{id}/approve` sets `hitl_approved = True`, `publish_adr_artifact` shall persist a versioned ADR artifact in `ArtifactService` and return its version metadata.
- E03-REQ-03 / OKR-4: FastAPI shall expose audit submission with SSE streaming (`text/event-stream`) and resumable `DatabaseSessionService` sessions, packaged in a valid `Dockerfile`.

## Implementation Notes

## Plan Change Log

## Review Triage Log

- Pass 1 (`quick`): 2 high, 2 medium, 1 low, 0 false, 0 maybe-false
  - `high` | `patch` | `src/archguard/api/app.py`: `POST /sessions` allows reusing an existing `session_id` with `hitl_approved=True` via `auto_create_session=True`, bypassing `INV-2`; reject existing `session_id` with `409` (`session_already_exists`).
  - `high` | `patch` | `src/archguard/api/app.py` & `src/archguard/tools/adr_publisher.py`: `POST /sessions/{id}/approve` relies on LLM choosing to call `publish_adr_artifact` without verifying `published_artifact` is set, falsely defaults `session_status` to `"completed"`, and only passes `filename` in prompt text.
  - `medium` | `patch` | `src/archguard/api/app.py`: `_event_stream` does not catch mid-stream exceptions to emit a safe SSE `error` event.
  - `low` | `patch` | `src/archguard/agent.py`: `_ADR_PUBLISHER_INSTRUCTION` uses `{adr_draft}` instead of `{adr_draft?}`.
  - `medium` | `patch` | `src/archguard/api/app.py`: Module-level `app = create_app()` eagerly runs `create_session_service()` and `create_artifact_service()` (`mkdir`) at import time instead of lazily in lifespan/startup.

## Design Notes

- Keep `build_root_agent` wiring `adr_publisher` as the 4th stage of `archguard_orchestrator` (`SequentialAgent`), updating `tests/test_parallel_review_squad.py` sub-agent count expectations accordingly (same pattern as Story 2.2).
- Share `_validate_state_model` / `ADRDocument` validation rather than duplicating ADR parsing in `adr_publisher.py` and `api/app.py`.
- `POST /sessions/{session_id}/approve` persists `hitl_approved = True` via `DatabaseSessionService.append_event` (or state delta event) and invokes `adr_publisher` / `publish_adr_artifact` through `Runner` so `ArtifactService` versioning and `require_architect_approval` run through the real ADK tool lifecycle.

## Verification

**Commands:**
- `uv run ruff check .` -- expected: exit 0, zero lint errors
- `uv run pytest -q` -- expected: all E01, E02, and Story 3.1 tests pass
- `docker build -t archguard-adk:test .` -- expected: image builds cleanly (if Docker daemon is available; otherwise verify `Dockerfile` syntax and `uvicorn` app import offline)

## Code Review

### 2026-12-06

**Code review complete.** 0 `decision-needed`, 10 `patch`, 0 `defer`, 4 rejected.

- [x] [Review][Patch] Unsanitized `filename` allows path traversal or `None` crash in `publish_adr_artifact` [src/archguard/tools/adr_publisher.py:73]
- [x] [Review][Patch] Non-streaming `POST /sessions` (`stream=False`) response path is untested [src/archguard/api/app.py:227]
- [x] [Review][Patch] Custom `filename` override via `target_artifact_filename` is untested [tests/test_hitl_and_api.py]
- [x] [Review][Patch] Persisted ADR artifact content and `Accepted` status transition are not verified [tests/test_hitl_and_api.py]
- [x] [Review][Patch] Orphaned `hitl_approved=True` and stale `published_artifact` on failed/skipped publish [src/archguard/api/app.py:390]
- [x] [Review][Patch] Unhandled exceptions in non-streaming `POST /sessions` and `POST /sessions/{id}/approve` [src/archguard/api/app.py:227]
- [x] [Review][Patch] Inconsistent whitespace validation on `user_id` across session endpoints [src/archguard/api/app.py:303]
- [x] [Review][Patch] Container hardening in `Dockerfile` (non-root user, pinned `uv`, `HEALTHCHECK`, direct `uvicorn`) [Dockerfile:9]
- [x] [Review][Patch] Inconsistent `session_status` default between `POST /sessions` and `GET /sessions/{id}` [src/archguard/api/app.py:322]
- [x] [Review][Patch] Missing SSE anti-buffering headers (`Cache-Control: no-cache`, `X-Accel-Buffering: no`) [src/archguard/api/app.py:296]

#### Rejected
- **R7 (low):** `hitl_approved_by` / `hitl_comment` stored in `Session.state` — intentional audit trail metadata; not required in `adr.md` or `GET /sessions/{id}`.
- **R8 (low):** Missing `GET /sessions/{id}/artifact` download endpoint — unrequested public API surface beyond `E03-REQ-02`/`E03-REQ-03`.
- **R9 (false):** Missing auth/SSO on session endpoints — explicit non-goal (`Non-goal: SSO corporativo completo (v2+)`) in `epic-hitl-gate-fastapi-tea-evals.md`.
- **R15 (false):** Intent-alignment surface notes (`docker build` offline, `adk eval` in Story `3.2`, C1 design) — descriptive / out of scope for Story `3.1`.
