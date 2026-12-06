---
title: 'Session History, ADR Download & Version Diff'
type: feature
ticket: '2'
created: '2026-12-06'
status: built
baseline_revision: '3f36ab5c68995d6e8cec628d3d4322ed0c89698b'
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

**Traces:** E04-REQ-04, E04-REQ-05, INV-1, OKR-1

**Problem:** After Story 4.1, users can submit RFPs and approve ADRs in the active session, but cannot browse past sessions, download published `adr.md` files from `ArtifactService`, or compare different published ADR versions.

**Approach:** Add `GET /sessions` (safe summary listing via `DatabaseSessionService.list_sessions`) and `GET /sessions/{id}/artifact` (version listing and `text/markdown` download via `BaseArtifactService.list_versions`/`load_artifact` with filename sanitization) in `src/archguard/api/app.py`, and integrate session history, download link, and safe DOM version diff viewer into `src/archguard/api/ui.py`.

## Boundaries & Constraints

**Always:** `INV-1` (never expose raw unredacted proposal/PII in `GET /sessions`, sanitize `filename` against path traversal, and render all history/diff content with `textContent`/`createElement`); preserve `FileArtifactService` (`E03`) and existing `POST /sessions` and `POST /sessions/{id}/approve` contracts.

**Never:** Do not introduce external frontend dependencies or modify ADK agent/callback pipelines.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E04-REQ-04 | Session list & artifact download | `GET /sessions?user_id=...` & `GET /sessions/{id}/artifact` | Lists sessions with safe metadata; downloads `text/markdown` with `Content-Disposition` or returns `versions` JSON when `list_versions=true` | `404` `ErrorEnvelope` when session/artifact/version missing; `422` for empty `user_id` or traversal `filename` |
| E04-REQ-05 | History & version diff in UI | Session with artifact versions `0` and `1` | History lists sessions; clicking loads session; Download fetches `adr.md`; Diff compares selected versions safely via DOM | Displays inline error alert if fetch/diff fails |

</frozen-after-approval>

## Code Map

- `src/archguard/api/app.py` -- Add `GET /sessions` and `GET /sessions/{session_id}/artifact` (with `_sanitize_artifact_filename` helper) -- Satisfies `E04-REQ-04` and `INV-1`.
- `src/archguard/api/ui.py` -- Add Session History panel, `adr.md` download button, and Version Diff viewer (`textContent`-only) -- Satisfies `E04-REQ-05` and `INV-1`.
- `tests/test_web_ui.py` -- Test `GET /sessions`, `GET /sessions/{id}/artifact` (versioned download, `list_versions=true`, `404` `ErrorEnvelope`, path traversal rejection), and UI markers/XSS safety -- Proves all ACs offline.

## Tasks

- [x] `src/archguard/api/app.py` -- Implement `GET /sessions` and `GET /sessions/{session_id}/artifact` with filename sanitization and versioned `text/markdown` download -- Satisfies `E04-REQ-04` and `INV-1`.
- [x] `src/archguard/api/ui.py` -- Add Session History panel, Download button, and safe DOM line-diff viewer for ADR versions -- Satisfies `E04-REQ-05` and `INV-1`.
- [x] `tests/test_web_ui.py` -- Add integration tests for `GET /sessions`, versioned `GET /sessions/{id}/artifact`, error cases, and UI controls -- Proves all ACs offline.

## Review Triage Log

### Pass 1 (`quick`)
- `high` (`tests/test_web_ui.py`): Fixed v0 assertion to match `_WebUiFakeLlm` (`ADR-UI-01:`).
- `medium` (`src/archguard/api/ui.py`): Cleared version `<select>` options before fetch and surfaced `ErrorEnvelope` on `!response.ok` in `refreshArtifactVersions`.
- `low` (`src/archguard/api/app.py`): Blocked `"` and ASCII control characters in `_sanitize_artifact_filename` to prevent `Content-Disposition` header injection; added test coverage.

## Verification

- `uv run ruff check .`
- `uv run pytest -q`

## Code Review

### 2026-12-06

> **Code review complete.** 0 `decision-needed`, 10 `patch`, 0 `defer`, 2 rejected.

- [x] [Review][Patch] Non-Latin-1 characters in filename cause 500 `UnicodeEncodeError` in Starlette headers [src/archguard/api/app.py:54]
- [x] [Review][Patch] Non-UTF-8 `inline_data.data` in `get_session_artifact` causes unhandled 500 `UnicodeDecodeError` [src/archguard/api/app.py:558]
- [x] [Review][Patch] `compareVersionsBtn` throws generic error instead of parsing `ErrorEnvelope` and leaves stale `#diff-output` visible [src/archguard/api/ui.py:1015]
- [x] [Review][Patch] Missing `currentSessionId` in-flight guard in `refreshArtifactVersions` and `compareVersionsBtn` [src/archguard/api/ui.py:661]
- [x] [Review][Patch] `GET /sessions` summary fields, `last_update_time` descending sort, and `user_id` isolation are unverified [tests/test_web_ui.py:321]
- [x] [Review][Patch] `GET /sessions/{session_id}/artifact` custom filename fallback from `published_artifact` is unverified [tests/test_web_ui.py:371]
- [x] [Review][Patch] Whitespace `user_id` (`422 invalid_user_id`) on `GET /sessions` and `GET /sessions/{id}/artifact` is unverified [tests/test_web_ui.py:404]
- [x] [Review][Patch] Web UI history/diff JS runtime behavior and `X-Artifact-*` headers are unverified [tests/test_web_ui.py:268]
- [x] [Review][Patch] Duplicated `user_id.strip()` validation and `default_status` computation across 3 endpoints [src/archguard/api/app.py:390]
- [x] [Review][Patch] Minor UI polish: sync `userIdInput.value` on history click, `await refreshArtifactVersions`, and disable `#compare-versions-btn` when `< 2` versions [src/archguard/api/ui.py:740]

#### Rejected
- `R6` (`low`): `computeLineDiff` `O(m * n)` DP table — ADR Markdown documents are small structured texts; adding Myers/fallback logic adds unnecessary complexity.
- `R20` (`false`): `ApproveSessionRequest._validate_filename` tightening — blocking `"` and ASCII control characters in `Content-Disposition` filenames is a security fix, not a contract break.
