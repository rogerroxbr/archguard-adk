---
title: 'RFP Submission, SSE Stream & HITL Review UI'
type: feature
ticket: '1'
created: '2026-12-06'
status: built
baseline_revision: '4e1f05ad8efc3cc81b1a63367e9837c64b00f0ab'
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

**Traces:** E04-REQ-01, E04-REQ-02, E04-REQ-03, INV-1, INV-2, OKR-1, OKR-4

**Problem:** ArchGuard exposes REST/SSE endpoints in `src/archguard/api/app.py`, but has no browser Web UI where users can submit RFPs/proposals, watch live SSE audit stages, inspect the `ADRDocument`, and perform explicit HITL approval.

**Approach:** Serve a lightweight, self-contained HTML/CSS/JS Web UI at `GET /` via `src/archguard/api/ui.py` and `src/archguard/api/app.py` that streams `POST /sessions`, loads `GET /sessions/{id}` using safe DOM (`textContent`) rendering, and triggers `POST /sessions/{id}/approve` only on explicit user click.

## Boundaries & Constraints

**Always:** `INV-1` (XSS-safe DOM rendering via `textContent`/`createElement`, zero raw `innerHTML` with user/ADR data); `INV-2` (never auto-approve — HITL approval requires explicit button click calling `POST /sessions/{id}/approve`); preserve all `E03` REST/SSE contracts.

**Never:** Do not implement `GET /sessions` history listing, `GET /sessions/{id}/artifact` download, or version diff (`4.2 — Session History, ADR Download & Version Diff`); do not add external Node/Vite build tooling or Streamlit.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E04-REQ-01 / OKR-4 | Web UI load & SSE submit | `GET /` and `POST /sessions` (`stream=True`) | Returns `200 text/html` with RFP form and SSE `ReadableStream` stage progress rendering | Displays `ErrorEnvelope` or SSE `error` message safely |
| E04-REQ-02 / E04-REQ-03 / INV-1 / INV-2 | ADR view & HITL approve | Session in `awaiting_hitl` with `adr_draft` | Renders all `ADRDocument` sections safely; Approve button calls `POST /sessions/{id}/approve` -> `completed` | Disables button during flight; shows API error if rejected |

</frozen-after-approval>

## Code Map

- `src/archguard/api/ui.py` -- Self-contained HTML/CSS/JS Web UI (`render_web_ui_html()`) with RFP submission, SSE `fetch` stream parser, safe DOM `ADRDocument` renderer, and explicit HITL approval controls (create).
- `src/archguard/api/app.py` -- Mount `GET /` returning `HTMLResponse(render_web_ui_html())` inside `create_app` (modify).
- `tests/test_web_ui.py` -- Offline `TestClient` tests for `GET /` (`text/html`), XSS-safe rendering markers, and end-to-end `POST /sessions` -> `GET /sessions/{id}` -> `POST /sessions/{id}/approve` backing the UI (create).

## Tasks & Acceptance

**Execution:**
- [x] `src/archguard/api/ui.py` -- Create self-contained Web UI (`render_web_ui_html()`) with RFP form, SSE stage log, safe DOM `ADRDocument` viewer, and HITL approve form -- Satisfies `E04-REQ-01`, `E04-REQ-02`, `E04-REQ-03`, `INV-1`, and `INV-2`.
- [x] `src/archguard/api/app.py` -- Expose `GET /` serving `HTMLResponse(render_web_ui_html())` -- Integrates Web UI into existing FastAPI `uvicorn` server.
- [x] `tests/test_web_ui.py` -- Verify `GET /` (`200 text/html`), UI safety invariants, and full API flow backing the UI -- Proves all ACs offline.

**Acceptance Criteria:**
- E04-REQ-01 / OKR-4: `GET /` serves `200 text/html` with RFP submission to `POST /sessions` (`stream=True`) and live SSE event handling.
- E04-REQ-02 / INV-1: The Web UI renders `ADRDocument` fields (`title`, `status`, `context`, `decision`, `consequences`, `risks`, `policy_references`) using safe DOM text escaping (`textContent`).
- E04-REQ-03 / INV-2 / OKR-1: The Web UI triggers `POST /sessions/{id}/approve` only on explicit architect click and displays `completed` + `published_artifact` metadata.

## Implementation Notes

## Plan Change Log

## Review Triage Log

- Pass 1 (`quick`): 0 high, 1 medium, 2 low, 0 false, 0 maybe-false
  - `medium` | `patch` | `src/archguard/api/ui.py`: `handleSseEvent` on SSE `error` returns without throwing, causing `rfpForm` to overwrite `streamStatus` with `"Stream finished."` instead of `"Failed."`.
  - `low` | `patch` | `src/archguard/api/ui.py`: `loadSession` does not clear stale `approveError` when loading a new session.
  - `low` | `patch` | `src/archguard/api/ui.py`: `readSseStream` breaks on `chunk.done` without flushing `decoder.decode()` or parsing a trailing block.

## Design Notes

- Keep `ui.py` as a clean Python module returning static HTML/CSS/JS with zero external CDN dependencies so it works offline and inside `Dockerfile` without extra static-file packaging config.

## Verification

**Commands:**
- `uv run ruff check .` -- expected: exit 0, zero lint errors
- `uv run pytest -q` -- expected: all E01–E03 and Story 4.1 tests pass
