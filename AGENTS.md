<!-- bmad:context -->
<!-- Verified 2026-12-06 against 1cbf2d7. Managed by bmad-project-context; edits inside this block are replaced on refresh. Keep anything you want preserved outside the markers. -->

## archguard-adk

Multi-agent technical proposal auditor built with Python and Google Agent Development Kit (ADK) to produce Architecture Decision Records (ADRs). Stack: Python `>=3.13`, `uv`, Google ADK (`google-adk[db]`), Pydantic, ChromaDB (local RAG), `mcp` (`McpToolset`), FastAPI (planned `E03`), and SQLite/PostgreSQL via `DatabaseSessionService`. Planning artifacts and tickets live in `_bmad-output/initiative-archguard-adk/`.

## Policy

- Use one branch per story and open a Pull Request to `main` when finished; never push feature work directly to `main`.
- Never commit API keys, tokens, `.env` files, or real client/PII data; use synthetic payloads in tests and `adk eval` datasets.
- Keep planning artifacts and tickets under `_bmad-output/initiative-archguard-adk/`.
- Write code, identifiers, docstrings, and commit messages in English; keep user-facing agent prompts and BMad docs in Portuguese unless specified otherwise.

## Where things are

- Active initiative & specs: `_bmad-output/initiative-archguard-adk/` (`initiative-archguard-adk.md`, `prd-archguard-adk/`, `arch-spine-archguard-adk/`, `tickets/`)
- BMad configuration: `_bmad/config.toml`
- Application package: `src/archguard/agent.py` (orchestrator), `config.py`, `runner.py`, `schemas.py`, `callbacks/pii_guardrail.py`, `tools/` (`rag_tool.py`, `mcp_tools.py`)
- Tests: `tests/` (`test_pii_guardrail.py`, `test_intake_and_session.py`, `test_rag_and_mcp.py`)

## Running and verifying

- Lint: `uv run ruff check .`
- Unit & offline integration tests: `uv run pytest -q` (uses fake `BaseLlm`, `tmp_path` SQLite/ChromaDB, and mocked MCP)
- TODO (`E03`): add `adk eval` suite (`tool_trajectory_avg_score >= 0.90` / `>= 0.85` CI gate) once `evals/` exists.

## Conventions that differ from defaults

- Attach `before_model_callback=redact_pii_before_model` to every `LlmAgent` that receives proposal or user content; never send unredacted prompts to the model.
- Gate `publish_adr_artifact` behind `before_tool_callback=require_architect_approval` (HITL); never auto-publish ADRs without `tool_context.state["hitl_approved"] == True`.
- Pass data between stages via typed Pydantic `output_schema` and dedicated `Session.state` `output_key`s (`proposal_spec`, `policy_context`, `arch_review`, `sec_review`, `finops_review`, `adr_draft`, `critic_feedback`), never free-form text parsing.
- Orchestrate macro stages deterministically with `SequentialAgent`, `ParallelAgent`, and `LoopAgent` (`max_iterations=3`), not free LLM routing.

<!-- /bmad:context -->
