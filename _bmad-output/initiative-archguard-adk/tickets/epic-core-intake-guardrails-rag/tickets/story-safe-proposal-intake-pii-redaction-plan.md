---
title: 'Safe Proposal Intake & PII Redaction'
type: feature
ticket: '1'
created: '2026-12-05'
status: built
baseline_revision: '3950afed331104914d17a0ed502b1ee8d2844761'
route: full
route_source: auto
risk: high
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

**Traces:** E01-REQ-01, E01-REQ-02, E01-REQ-03, E01-REQ-04, E01-REQ-05, E01-REQ-08, INV-1, INV-3, OKR-3, OKR-4

**Problem:** The repository is greenfield and lacks the Python package, typed `Session.state` contracts, SQLite session persistence, and P0 PII redaction guardrail required before any proposal reaches an LLM.

**Approach:** Scaffold the `uv`/Python project (`pyproject.toml`, `ArchGuardSettings`), define shared Pydantic schemas (`ProposalSpec`, `PolicyContext`), implement `redact_pii_before_model` as a `before_model_callback`, wire `intake_and_research_agent` with `DatabaseSessionService` and OpenTelemetry stage timing, and verify with unit/integration tests.

## Boundaries & Constraints

**Always:** `INV-1` (`redact_pii_before_model` redacts CPFs, API keys, Bearer tokens, and corporate emails before any `LlmAgent` request); `INV-3` (`archguard_orchestrator` uses deterministic `SequentialAgent`, `ParallelAgent`, and `LoopAgent` rather than free LLM routing).

**Never:** Do not implement `ChromaDB` RAG or `MCPToolset` fallback (`1.2`), parallel specialist reviewers or ADR synthesis loop (`E02`), or HITL gate / FastAPI endpoints (`E03`); never hardcode model IDs or commit secrets/real PII.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
| ---- | ---------- | -------------- | --------------------------- | ---------------- |
| E01-REQ-01 / INV-1 / OKR-3 | PII & secret redaction | Synthetic prompt with CPF, API key, Bearer token, corporate email | All patterns masked before model call (`0` leaks) | Deterministic regex replacement; never passes raw value |
| E01-REQ-02 | Valid proposal intake | Valid Markdown or extracted PDF text via runner | `Session.state["proposal_spec"]` matches `ProposalSpec` | Pydantic validation error if schema malformed |
| E01-REQ-03 | Empty or blank input | `""` or whitespace-only proposal text | Validation error raised before model invocation | Fast-fail `ValueError`; zero LLM calls |
| E01-REQ-04 | Env-based model config | `ARCHGUARD_MODEL_FAST` / defaults in `ArchGuardSettings` | Settings resolve model tier IDs from env | Pydantic settings validation error on invalid config |
| E01-REQ-05 | SQLite session persistence | `DatabaseSessionService` initialized with SQLite URL | `Session.state["proposal_spec"]` persisted and reloaded by `session_id` | Raises explicit storage error if DB URL invalid |
| E01-REQ-08 / OKR-4 | Stage latency tracing | `intake_and_research_agent` run with OpenTelemetry tracer | Span records duration without unredacted proposal text | Tracer no-ops cleanly if exporter unconfigured |

</frozen-after-approval>

## Code Map

- `pyproject.toml` -- Project dependencies (`google-adk>=2.15.1`, `pydantic>=2.14.3`, `pydantic-settings`, `opentelemetry-sdk`), `ruff`, and `pytest` config (greenfield: create).
- `src/archguard/__init__.py` -- Package root (create).
- `src/archguard/config.py` -- `ArchGuardSettings` resolving `model_fast`, `model_reasoning`, and `session_db_url` from env (`AD-4`) (create).
- `src/archguard/schemas.py` -- `ProposalSpec` and `PolicyContext` Pydantic v2 contracts (`AD-3`) (create).
- `src/archguard/callbacks/pii_guardrail.py` -- `redact_pii_before_model` `before_model_callback` (`INV-1`) (create).
- `src/archguard/agent.py` -- `intake_and_research_agent` (`LlmAgent` with `output_schema=ProposalSpec`, `output_key="proposal_spec"`, `before_model_callback=redact_pii_before_model`) and `root_agent` (`SequentialAgent`) (create).
- `src/archguard/runner.py` -- Helper creating `DatabaseSessionService` + ADK `Runner` with input validation and OpenTelemetry span timing (create).
- `tests/test_pii_guardrail.py` -- P0 unit tests for `redact_pii_before_model` (`INV-1`, `OKR-3`) (create).
- `tests/test_intake_and_session.py` -- Integration tests for empty-input rejection, `ProposalSpec` extraction, SQLite session resume, and PII-free OpenTelemetry spans (create).

## Tasks & Acceptance

**Execution:**

- [x] `pyproject.toml` -- Define Python `>=3.13`, `google-adk`, `pydantic`, `pydantic-settings`, `opentelemetry-sdk`, and dev dependencies (`pytest`, `pytest-asyncio`, `ruff`) -- Establishes `uv` runtime and CI lint/test gates.
- [x] `src/archguard/config.py` and `src/archguard/schemas.py` -- Implement `ArchGuardSettings` (`AD-4`) and Pydantic contracts `ProposalSpec` and `PolicyContext` (`AD-3`) -- Provides shared typed state contracts without hardcoding model IDs.
- [x] `src/archguard/callbacks/pii_guardrail.py` -- Implement `redact_pii_before_model` masking CPFs, API keys, Bearer tokens, and emails across `LlmRequest.contents` -- Enforces `INV-1` and `OKR-3` before any model call.
- [x] `src/archguard/agent.py` and `src/archguard/runner.py` -- Wire `intake_and_research_agent`, `root_agent` (`SequentialAgent`), `DatabaseSessionService` (SQLite), empty-input fast-fail, and OpenTelemetry span timing -- Satisfies `E01-REQ-02`, `E01-REQ-03`, `E01-REQ-05`, `E01-REQ-08`, and `INV-3`.
- [x] `tests/test_pii_guardrail.py` and `tests/test_intake_and_session.py` -- Add P0 PII redaction unit tests and intake/SQLite/tracing tests covering every row in the I/O Matrix -- Proves all ACs deterministically without live LLM calls.

**Acceptance Criteria:**

- E01-REQ-01 / OKR-3: WHEN synthetic proposals containing CPFs, API keys, Bearer tokens, or corporate emails are passed to `redact_pii_before_model`, the callback shall mask all sensitive tokens before model invocation.
- E01-REQ-02 / E01-REQ-05: WHEN valid proposal text runs through the intake runner, `DatabaseSessionService` shall persist `Session.state["proposal_spec"]` as a valid `ProposalSpec` in SQLite.
- E01-REQ-03: IF proposal input is empty or whitespace-only, THEN the runner shall raise `ValueError` without invoking the LLM.
- E01-REQ-08 / OKR-4: WHEN an intake run finishes, OpenTelemetry shall record stage latency without unredacted proposal text in span attributes.

## Implementation Notes

## Plan Change Log

## Review Triage Log

- Pass 1 (`quick`): 1 high, 1 medium, 0 low, 1 false, 0 maybe-false
  - `medium` | `patch` | `src/archguard/runner.py`: `create_runner` falls back to module-level `root_agent` instead of `build_root_agent(settings=settings)`, ignoring custom `ArchGuardSettings.model_fast` (`E01-REQ-04`, `AD-4`).
  - `false` | `rejected` | `src/archguard/agent.py`: ADK CLI/`adk eval` requires module-level `root_agent`, and `ValidationError` on invalid env config is expected per I/O Matrix `E01-REQ-04`.
  - `high` | `patch` | `src/archguard/callbacks/pii_guardrail.py`: `redact_pii_before_model` skips `list` or `Part` `system_instruction` values because `_redact_content_parts` only checks `.parts` (`INV-1`, `OKR-3`).

## Design Notes

- Keep `redact_pii_before_model` pure and deterministic on `LlmRequest.contents` parts so it runs identically in unit tests and live ADK `Runner` sessions.
- Configure `DatabaseSessionService(db_url=settings.session_db_url)` via `sqlite+aiosqlite:///...` (default local file) so `1.2` and `E03` reuse the same session factory without schema changes.
- Use `InMemorySpanExporter` in tests to assert OpenTelemetry span duration and absence of raw PII.

## Verification

**Commands:**

- `uv run ruff check .` -- expected: exit 0, zero lint errors
- `uv run pytest -q` -- expected: all P0 PII, intake, SQLite persistence, and tracing tests pass


## Code Review

### 2026-12-05
**Code review complete.** 0 `decision-needed`, 6 `patch`, 0 `defer`, 7 rejected.

- [x] [Review][Patch] OpenTelemetry span records exception details by default (`record_exception=False` needed to prevent PII in span events) [src/archguard/runner.py:72]
- [x] [Review][Patch] Non-text `Part` fields (`function_call.args`, `function_response.response`, `executable_code.code`, `code_execution_result.output`) are not redacted [src/archguard/callbacks/pii_guardrail.py:42]
- [x] [Review][Patch] Secret redaction misses special-character key-value secrets, `Authorization: Basic`, `password=`, PEM keys, and credentialed URLs [src/archguard/callbacks/pii_guardrail.py:16]
- [x] [Review][Patch] `run_intake` does not validate `session_id`/`user_id` and does not dispose internally created `DatabaseSessionService` [src/archguard/runner.py:55]
- [x] [Review][Patch] `run_intake` does not verify `Session.state["proposal_spec"]` was populated and valid [src/archguard/runner.py:86]
- [x] [Review][Patch] Missing tests for `AKIA`/`xox` patterns, `PolicyContext`, `span.events` PII absence, and missing `proposal_spec` error handling [tests/test_pii_guardrail.py:1]

**Rejected:**
- `R3` (`low`): CPF check-digit validation would reject synthetic test CPFs like `98765432100`; conservative masking is safer for `OKR-3`.
- `R7` (`false`): ADK CLI/`adk eval` requires module-level `root_agent`, and invalid env config raising `ValidationError` is expected per `E01-REQ-04`.
- `R8` (`low`): Cosmetic list-item whitespace validator adds complexity for negligible gain.
- `R11` (`low`): ADK `Runner` wraps `contents` in `types.Content`; raw `str`/`dict` in `contents` is unreachable via `Runner`.
- `R12` (`low`): Passing whitespace `model="   "` to `build_intake_agent` is unlikely caller misuse.
- `R14` (`false`): Wrapper-level validation/OTel in `runner.py` matches the approved plan.
- `R15` (`false`): Offline `_FakeIntakeLlm` and deferring `ParallelAgent`/`LoopAgent` to `E02` match the approved plan.
