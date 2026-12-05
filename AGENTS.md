<!-- bmad:context -->
<!-- Verified 2026-12-05 (greenfield; no git HEAD SHA yet). Managed by bmad-project-context; edits inside this block are replaced on refresh. Keep anything you want preserved outside the markers. -->

## archguard-adk

Multi-agent technical proposal auditor built with Python and Google Agent Development Kit (ADK) to produce Architecture Decision Records (ADRs). Decided stack: Python, Google ADK, Pydantic, ChromaDB (local RAG), MCPToolset, FastAPI, and SQLite/PostgreSQL via `DatabaseSessionService`. Planning artifacts and tickets live in `_bmad-output/initiative-archguard-adk/`.

## Policy

- Use one branch per story and open a Pull Request to `main` when finished; never push feature work directly to `main`.
- Never commit API keys, tokens, `.env` files, or real client/PII data; use synthetic payloads in tests and `adk eval` datasets.
- Keep planning artifacts and tickets under `_bmad-output/initiative-archguard-adk/`.
- Write code, identifiers, docstrings, and commit messages in English; keep user-facing agent prompts and BMad docs in Portuguese unless specified otherwise.

## Where things are

- Active initiative & specs: `_bmad-output/initiative-archguard-adk/` (`initiative-archguard-adk.md`, `prd-archguard-adk/`, `arch-spine-archguard-adk/`, `tickets/`)
- BMad configuration: `_bmad/config.toml`
- Planned application package (not created yet): `src/archguard/agent.py` (orchestrator), `callbacks/`, `tools/`, `schemas`

## Running and verifying

- TODO (greenfield): define Python version, dependencies, and `ruff`/`pytest` config in `pyproject.toml` using `uv`.
- TODO (greenfield): verify unit/integration tests (`pytest` via `uv run`), P0 PII/HITL callback gates, and `adk eval` suite (`tool_trajectory_avg_score >= 0.90` / `>= 0.85` CI gate) once `src/archguard/` exists; refresh this block after the first code milestone.

## Conventions that differ from defaults

- Attach `before_model_callback=redact_pii_before_model` to every `LlmAgent` that receives proposal or user content; never send unredacted prompts to the model.
- Gate `publish_adr_artifact` behind `before_tool_callback=require_architect_approval` (HITL); never auto-publish ADRs without `tool_context.state["hitl_approved"] == True`.
- Pass data between stages via typed Pydantic `output_schema` and dedicated `Session.state` `output_key`s (`proposal_spec`, `policy_context`, `arch_review`, `sec_review`, `finops_review`, `adr_draft`, `critic_feedback`), never free-form text parsing.
- Orchestrate macro stages deterministically with `SequentialAgent`, `ParallelAgent`, and `LoopAgent` (`max_iterations=3`), not free LLM routing.

<!-- /bmad:context -->
