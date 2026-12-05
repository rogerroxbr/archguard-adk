---
title: 'Local Policy RAG & Degraded MCP Fallback'
type: feature
ticket: '2'
created: '2026-12-05'
status: built
baseline_revision: 'cebdd31f9aea56a31fa704e5b1dbcb341598ae1d'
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

**Traces:** E01-REQ-06, E01-REQ-07, E01-REQ-08, INV-1, INV-3, OKR-2, OKR-4

**Problem:** `intake_and_research_agent` currently extracts `ProposalSpec` without consulting internal policies in `ChromaDB` or falling back to external read-only `MCPToolset` documentation when local coverage is insufficient.

**Approach:** Add embedded `ChromaDB` policy retrieval (`retrieve_policy`, `evaluate_retrieval`), conditional read-only `MCPToolset` fallback with timeout and graceful degradation (`AD-5`), wire the tools into `intake_and_research_agent`, and verify both `PolicyContext` population and OTel tracing without live network/LLM calls.

## Boundaries & Constraints

**Always:** `INV-1` (`redact_pii_before_model` remains attached to `intake_and_research_agent` and redacts PII/secrets before every model call); `INV-3` (`archguard_orchestrator` keeps deterministic `SequentialAgent` orchestration); preserve `ProposalSpec` and `DatabaseSessionService` behavior from Story `1.1`.

**Never:** Do not implement parallel specialist reviewers or ADR synthesis loop (`E02`), HITL gate or FastAPI endpoints (`E03`), or invent normative rules when `MCPToolset` fails or times out (`AD-5`).

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E01-REQ-06 / OKR-2 | Local policy RAG hit | `ProposalSpec` matching policies indexed in embedded `ChromaDB` | `Session.state["policy_context"]` populated with excerpts and citable `sources`; MCP fallback not called | Empty collection returns empty matches with `sufficient=False` |
| E01-REQ-07 | MCP fallback succeeds | `evaluate_retrieval` returns `sufficient=False` and read-only MCP responds | `PolicyContext` includes external read-only sources and `mcp_fallback_used=True` | Read-only scope enforced |
| E01-REQ-07 | MCP timeout or failure | `evaluate_retrieval` returns `sufficient=False` and MCP raises `TimeoutError` / `RuntimeError` | Pipeline completes with local `PolicyContext` and logs explicit gap in `open_questions` (`AD-5`) | Degrades cleanly; never invents norms |
| E01-REQ-08 / OKR-4 | Intake run with RAG/MCP | Full intake run via `run_intake` | OTel span `archguard.intake` records stage latency without PII | Span `record_exception=False` |

</frozen-after-approval>

## Code Map

- `pyproject.toml` -- Add `chromadb>=1.5.9` dependency (modify).
- `src/archguard/config.py` -- Add `chroma_persist_dir`, `chroma_collection_name`, `rag_top_k`, `rag_min_score`, `mcp_server_command`, `mcp_server_args`, and `mcp_timeout_seconds` to `ArchGuardSettings` (modify).
- `src/archguard/tools/__init__.py` -- Export RAG and MCP tool functions (create).
- `src/archguard/tools/rag_tool.py` -- Implement `index_policies`, `retrieve_policy`, and `evaluate_retrieval` backed by embedded `chromadb.PersistentClient` updating `Session.state["policy_context"]` (create).
- `src/archguard/tools/mcp_tools.py` -- Implement `get_mcp_toolset` (optional read-only `MCPToolset`) and `query_mcp_with_fallback` with timeout and graceful degradation (`AD-5`) (create).
- `src/archguard/agent.py` -- Attach `[retrieve_policy, evaluate_retrieval, query_mcp_with_fallback]` with bound `ArchGuardSettings` to `build_intake_agent` and update `_INTAKE_INSTRUCTION` (modify).
- `tests/test_rag_and_mcp.py` -- Unit and integration tests covering every row in the I/O Matrix (`ChromaDB` hit, MCP fallback success, MCP timeout/error degradation, and OTel tracing with tool calls) (create).

## Tasks & Acceptance

**Execution:**
- [x] `pyproject.toml` and `src/archguard/config.py` -- Add `chromadb>=1.5.9` and `ArchGuardSettings` RAG/MCP fields -- Enables embedded vector storage and configurable MCP timeouts (`AD-4`, `AD-5`).
- [x] `src/archguard/tools/rag_tool.py` and `src/archguard/tools/__init__.py` -- Implement `index_policies`, `retrieve_policy`, and `evaluate_retrieval` updating `tool_context.state["policy_context"]` -- Satisfies `E01-REQ-06` and `OKR-2` with verifiable source citations.
- [x] `src/archguard/tools/mcp_tools.py` -- Implement `get_mcp_toolset` and `query_mcp_with_fallback` with `asyncio.wait_for` timeout and degraded `open_questions` logging -- Satisfies `E01-REQ-07` and `AD-5` without inventing norms on failure.
- [x] `src/archguard/agent.py` -- Wire RAG/MCP tools into `build_intake_agent` preserving `redact_pii_before_model` and `ProposalSpec` output -- Integrates policy retrieval into `intake_and_research_agent`.
- [x] `tests/test_rag_and_mcp.py` -- Test `ChromaDB` retrieval, `evaluate_retrieval` gating, MCP fallback success, MCP timeout/error degradation, and full `run_intake` OTel tracing -- Proves all ACs deterministically offline.

**Acceptance Criteria:**
- E01-REQ-06 / OKR-2: WHEN `intake_and_research_agent` evaluates a proposal covered by local policies, `retrieve_policy` and `evaluate_retrieval` shall populate `Session.state["policy_context"]` with citable sources.
- E01-REQ-07: IF `evaluate_retrieval` returns `sufficient=False`, THEN `query_mcp_with_fallback` shall query read-only MCP sources or record an explicit gap in `open_questions` on timeout/failure.
- E01-REQ-08 / OKR-4: WHEN intake completes with RAG/MCP tools, OpenTelemetry shall record stage latency without PII in attributes or events.

## Implementation Notes

## Plan Change Log

## Review Triage Log

- Pass 1 (`quick`): 1 high, 3 medium, 0 low, 0 false, 0 maybe-false
  - `high` | `patch` | `src/archguard/agent.py`: Attaching `get_mcp_toolset` directly to `tools` bypasses `evaluate_retrieval` gating and `query_mcp_with_fallback` timeout/degradation, and leaks an unclosed `McpToolset`.
  - `medium` | `patch` | `src/archguard/tools/rag_tool.py`, `src/archguard/tools/mcp_tools.py`, `src/archguard/agent.py`: Tool functions call `get_settings()` instead of honoring `settings` passed to `build_intake_agent`/`run_intake`.
  - `medium` | `patch` | `src/archguard/tools/mcp_tools.py`: `_execute_mcp_query` drops standard MCP `{"content": [{"type": "text", "text": "..."}]}` responses.
  - `medium` | `patch` | `src/archguard/tools/rag_tool.py`: `retrieve_policy` merges chunks with `score < rag_min_score` into `Session.state["policy_context"]`.

## Design Notes

- Keep `retrieve_policy`, `evaluate_retrieval`, and `query_mcp_with_fallback` writing/merging `PolicyContext` into `tool_context.state["policy_context"]` so `intake_and_research_agent` can keep `output_schema=ProposalSpec` and `output_key="proposal_spec"` intact.
- Use `chromadb.PersistentClient` with a deterministic local embedding/default function in tests (and `tmp_path` isolation) so tests never download models or hit external networks.

## Verification

**Commands:**
- `uv run ruff check .` -- expected: exit 0, zero lint errors
- `uv run pytest -q` -- expected: all Story 1.1 and Story 1.2 tests pass


## Code Review

### 2026-12-05 (PR #2)
**Code review complete.** 0 `decision-needed`, 4 `patch`, 0 `defer`, 3 rejected.

- [x] [Review][Patch] Redact outbound RAG and MCP query strings via `redact_text` (`INV-1`) [src/archguard/tools/rag_tool.py:130]
- [x] [Review][Patch] Guard empty/`None` MCP responses, `fetch_` prefix, and `None` tool names in `_execute_mcp_query` / `query_mcp_with_fallback` [src/archguard/tools/mcp_tools.py:54]
- [x] [Review][Patch] Guard `NaN`/`None` distances, `policy_context: None`, `_rag_last_scores: None`, and missing `id` in `rag_tool.py` [src/archguard/tools/rag_tool.py:90]
- [x] [Review][Patch] Add tests for `get_mcp_toolset` configured construction, non-env `settings` propagation on RAG miss, outbound PII redaction, and empty MCP degradation [tests/test_rag_and_mcp.py:1]
