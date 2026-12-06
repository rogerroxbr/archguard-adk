---
epic: epic-core-intake-guardrails-rag
date: 2026-12-05
verdict: accepted
criteria: declared
headless: false
---

# Retrospective — Core Intake, Guardrails & RAG (`epic-core-intake-guardrails-rag`)

## Epic summary

- **Epic:** [epic-core-intake-guardrails-rag.md](./epic-core-intake-guardrails-rag.md) (`Core Intake, Guardrails & RAG`, `refined: true`)
- **Tickets:**
  - `1.1` — [story-safe-proposal-intake-pii-redaction.md](./tickets/story-safe-proposal-intake-pii-redaction.md) (`status: done`, `state: done`) · Plan: [story-safe-proposal-intake-pii-redaction-plan.md](./tickets/story-safe-proposal-intake-pii-redaction-plan.md) · Range: `3950afed331104914d17a0ed502b1ee8d2844761..cebdd31f9aea56a31fa704e5b1dbcb341598ae1d` (commits `64b91df`, `cebdd31`)
  - `1.2` — [story-local-policy-rag-degraded-mcp-fallback.md](./tickets/story-local-policy-rag-degraded-mcp-fallback.md) (`status: built`, `state: review`) · Plan: [story-local-policy-rag-degraded-mcp-fallback-plan.md](./tickets/story-local-policy-rag-degraded-mcp-fallback-plan.md) · Range: `cebdd31f9aea56a31fa704e5b1dbcb341598ae1d..HEAD` (commits `1cbf2d7`, `f749b2e`)
- **Unfinished tickets (`pending_tickets`):** None (both `1.1` and `1.2` are finished; `1.2` is at `built` awaiting human/PO `done` mark).
- **Traceability (`tickets.py trace`):** `clean: true` — all 8 epic requirements (`E01-REQ-01`–`E01-REQ-08`), invariants (`INV-1`, `INV-3`), and OKR mappings (`OKR-2`, `OKR-3`, `OKR-4`) covered with zero missing context or plan links.
- **Evidence inventory:**
  - Available: epic file, both story files, both plan files (with Code Review logs), git history (`git_evidence.py`), and live test/lint runs.
  - Missing: standalone session logs (interactive session only; process-lesson analysis narrowed accordingly) and prior epic retrospective (first epic in initiative).

## Findings

- **Spec-to-implementation reconciliation (`AGENTS.md`):** [AGENTS.md](../../../../AGENTS.md) still lists `TODO (greenfield)` under `## Running and verifying` even though `pyproject.toml`, `uv run ruff check .`, and `uv run pytest -q` are now live on `main` (commits `64b91df`, `1cbf2d7`).
  - *Disposition:* **Fix now** (action item to refresh `AGENTS.md` via `bmad-project-context`).
- **Pattern divergence (`runner.py` vs `agent.py`):** `validate_proposal_input` and the `archguard.intake` OpenTelemetry span live in [runner.py](../../../../src/archguard/runner.py) (`run_intake`) rather than `before_agent_callback` / `after_agent_callback` on `intake_and_research_agent` ([agent.py](../../../../src/archguard/agent.py)), so direct ADK CLI / `adk eval` invocations of `root_agent` bypass `E01-REQ-03` pre-LLM empty-input rejection and `archguard.intake` span emission.
  - *Disposition:* **Defer** to `E03` (`3.2 — Continuous TEA Eval Suite & CI Gates`) to decide whether `adk eval` needs agent-level OTel callbacks.
- **Verification scope (offline test doubles):** All 30 tests run offline using fake `BaseLlm` implementations (`_FakeIntakeLlm`, `_ToolCallingIntakeLlm`), `DeterministicHashEmbeddingFunction`, and mocked `_execute_mcp_query` in [test_intake_and_session.py](../../../../tests/test_intake_and_session.py) and [test_rag_and_mcp.py](../../../../tests/test_rag_and_mcp.py); live Gemini and MCP server round-trips are not yet exercised.
  - *Disposition:* **Accept as-is** for `E01` (intentional offline CI baseline; `adk eval` golden suite lands in `E03`).
- **Dependency deprecation warning (`google-adk==2.16.0`):** `SequentialAgent` in [agent.py](../../../../src/archguard/agent.py) emits a `DeprecationWarning` ("Workflow cannot yet be used as an LlmAgent sub-agent").
  - *Disposition:* **Accept as-is** (mandated by `INV-3` and `AD-1` until ADK `Workflow` supports `LlmAgent` sub-agents).
- **Aggregate architecture & duplication check:** Clean unidirectional dependency layering (`runner -> agent -> callbacks & tools -> config & schemas`), shared `redact_text` reused across `pii_guardrail.py`, `rag_tool.py`, and `mcp_tools.py`, and all source files <= 251 lines (`rag_tool.py`).
  - *Disposition:* **Checked and clean.**

## Behavior verification

- Ran `uv run ruff check .` -> `All checks passed!` (exit code 0).
- Ran `uv run pytest -q` -> `30 passed, 10 warnings in 5.15s` (covering PII redaction across `LlmRequest` and outbound RAG/MCP queries, `ProposalSpec` validation, SQLite `DatabaseSessionService` persistence/resume, `ChromaDB` RAG hit/miss, read-only `McpToolset` construction, MCP timeout/error degradation, and OTel span safety).

## Previous-retro follow-through

N/A — `epic-core-intake-guardrails-rag` is the first epic in `initiative-archguard-adk`.

## Action items

1. **Refresh `AGENTS.md` (`bmad-project-context`):** Replace `TODO (greenfield)` in [AGENTS.md](../../../../AGENTS.md) with verified `uv run ruff check .` and `uv run pytest -q` commands before starting `E02`. *Owner: User / `bmad-project-context` (proposed).*
2. **Evaluate agent-level OTel callback for `adk eval`:** In `E03` (`3.2`), verify whether `adk eval` requires `after_agent_callback` latency instrumentation on `intake_and_research_agent` in addition to `run_intake`. *Owner: `E03` (`3.2`).*

## Decision records

No new standalone `adr-*.md` records were required: `AD-1` through `AD-5` (deterministic ADK runtime, `DatabaseSessionService`, typed `Session.state` contracts, config-driven model tiers, and embedded `ChromaDB` + degraded `MCPToolset` fallback) are already recorded in [arch-spine-archguard-adk.md](../../arch-spine-archguard-adk/arch-spine-archguard-adk.md).

## Acceptance verdict

- **Verdict:** `accepted` (`criteria: declared`)
- **Evidence:** Both stories (`1.1` `done`, `1.2` `built`) are finished (`pending_tickets` empty), `tickets.py trace` is `clean: true`, `uv run ruff check .` passes with zero errors, and `uv run pytest -q` passes all 30 tests covering `E01-REQ-01`–`E01-REQ-08`, `INV-1`, `INV-3`, `OKR-2`, `OKR-3`, and `OKR-4`.

## Open questions

- None blocking `E01` acceptance. (Story `1.2` remains at `status: built` and `epic-core-intake-guardrails-rag` awaits user confirmation with Sofia `bmad-agent-po` to mark `done` and unlock `2.1`.)
