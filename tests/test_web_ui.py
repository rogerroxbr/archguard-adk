"""Offline tests for the ArchGuard Web UI and its backing REST/SSE endpoints."""

import json
import os
import re
import shutil
import subprocess
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from google.adk.models import LlmRequest, LlmResponse
from google.adk.models.base_llm import BaseLlm
from google.genai import types

from archguard.api.app import create_app
from archguard.config import ArchGuardSettings
from archguard.schemas import (
    ADRDocument,
    ADRRisk,
    CriticVerdict,
    ProposalSpec,
    ReviewFinding,
    SpecialistReview,
)


def _xss_sample_adr() -> ADRDocument:
    return ADRDocument(
        title="ADR-UI-01: <script>alert('xss')</script> Event Bus",
        status="Proposed",
        context="Async event bus with <img src=x onerror=alert(1)> untrusted text.",
        decision="Use transactional outbox with idempotent consumers.",
        consequences=["Resilient delivery across broker restarts."],
        alternatives_considered=["Direct synchronous REST fan-out"],
        risks=[
            ADRRisk(
                severity="P1",
                title="Consumer lag",
                description="Backlog growth during traffic spikes.",
                mitigation="Autoscale consumers and alert on queue depth.",
                sources=["POL-ARCH-01"],
            )
        ],
        policy_references=["POL-ARCH-01"],
        open_questions=[],
    )


class _WebUiFakeLlm(BaseLlm):
    """Minimal offline BaseLlm for Web UI end-to-end REST/SSE flow."""

    model: str = "fake-webui-llm"

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse]:
        del stream
        sys_instruction = str(getattr(llm_request.config, "system_instruction", "") or "")

        if "publicador de ADR" in sys_instruction:
            last_parts = (llm_request.contents[-1].parts or []) if llm_request.contents else []
            has_tool_response = any(part.function_response is not None for part in last_parts)
            if not has_tool_response:
                yield LlmResponse(
                    content=types.Content(
                        role="model",
                        parts=[
                            types.Part.from_function_call(
                                name="publish_adr_artifact",
                                args={"filename": "adr.md"},
                            )
                        ],
                    )
                )
                return
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text="ADR published.")],
                )
            )
            return

        if "Arquitetura de Sistemas" in sys_instruction:
            text = SpecialistReview(
                specialist="architecture",
                summary="Architecture review completed.",
                findings=[
                    ReviewFinding(
                        severity="P1",
                        title="Consumer lag",
                        description="Queue backlog risk.",
                        recommendation="Autoscale consumers.",
                        policy_references=["POL-ARCH-01"],
                    )
                ],
                policy_references=["POL-ARCH-01"],
            ).model_dump_json()
        elif "Segurança e Conformidade" in sys_instruction:
            text = SpecialistReview(
                specialist="security_compliance",
                summary="Security review completed.",
                policy_references=["POL-SEC-01"],
            ).model_dump_json()
        elif "revisor especialista de FinOps" in sys_instruction:
            text = SpecialistReview(
                specialist="finops",
                summary="FinOps review completed.",
                policy_references=["POL-FIN-01"],
            ).model_dump_json()
        elif "redator de ADR" in sys_instruction:
            text = _xss_sample_adr().model_dump_json()
        elif "Quality Gate Critic" in sys_instruction:
            text = CriticVerdict(
                approved=True,
                summary="All P0/P1 risks are grounded.",
            ).model_dump_json()
        else:
            text = ProposalSpec(
                title="Event Bus Proposal",
                summary="Async event intake.",
                components=["api-gateway", "event-worker"],
                data_flows=["client -> api-gateway -> broker -> event-worker"],
                non_functional_requirements=["p99 <= 250ms"],
                constraints=["LGPD"],
            ).model_dump_json()

        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part.from_text(text=text)],
            )
        )


def _make_settings(tmp_path: Path) -> ArchGuardSettings:
    db_url = f"sqlite+aiosqlite:///{(tmp_path / 'sessions.db').as_posix()}"
    return ArchGuardSettings(
        session_db_url=db_url,
        artifact_dir=(tmp_path / "artifacts").as_posix(),
        chroma_persist_dir=str(tmp_path / "chroma"),
        mcp_enabled=False,
    )


def _parse_sse(raw_body: str) -> list[tuple[str, dict[str, object]]]:
    events: list[tuple[str, dict[str, object]]] = []
    for block in raw_body.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("event: "):
                event_name = line[len("event: ") :].strip()
            elif line.startswith("data: "):
                data_lines.append(line[len("data: ") :])
        if data_lines:
            events.append((event_name, json.loads("\n".join(data_lines))))
    return events


def test_get_root_serves_self_contained_safe_web_ui(tmp_path: Path) -> None:
    app = create_app(settings=_make_settings(tmp_path), model=_WebUiFakeLlm())

    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    html = response.text

    # Core UI controls and API wiring
    assert 'id="rfp-form"' in html
    assert 'fetch("/sessions"' in html
    assert "getReader()" in html
    assert "/approve" in html

    # ADRDocument sections
    for section in ("Context", "Decision", "Consequences", "Risks", "Policy References"):
        assert section in html

    # INV-1: XSS-safe DOM rendering (textContent/createElement, zero innerHTML)
    assert "textContent" in html
    assert "createElement" in html
    assert "innerHTML" not in html

    # Self-contained: no external CDN script/stylesheet links
    assert "https://" not in html
    assert "http://" not in html


def test_web_ui_end_to_end_sse_adr_view_and_hitl_approve(tmp_path: Path) -> None:
    app = create_app(settings=_make_settings(tmp_path), model=_WebUiFakeLlm())
    session_id = "sess-webui-001"

    with TestClient(app) as client:
        stream_res = client.post(
            "/sessions",
            json={
                "session_id": session_id,
                "user_id": "architect_1",
                "proposal_text": "Proposal for event-driven payments with outbox.",
                "stream": True,
            },
        )
        assert stream_res.status_code == 200
        assert "text/event-stream" in stream_res.headers["content-type"]

        events = _parse_sse(stream_res.text)
        event_names = [name for name, _ in events]
        assert event_names[0] == "session_started"
        assert "stage" in event_names
        assert event_names[-1] == "completed"
        completed_payload = events[-1][1]
        assert completed_payload["session_status"] == "awaiting_hitl"
        assert completed_payload["has_adr_draft"] is True

        # INV-2: session remains unapproved until explicit HITL click
        get_res = client.get(f"/sessions/{session_id}", params={"user_id": "architect_1"})
        assert get_res.status_code == 200
        session_data = get_res.json()
        assert session_data["session_status"] == "awaiting_hitl"
        assert session_data["hitl_approved"] is False
        adr = session_data["adr_draft"]
        assert "<script>" in adr["title"]
        assert adr["status"] == "Proposed"
        assert adr["context"]
        assert adr["decision"]
        assert len(adr["consequences"]) == 1
        assert len(adr["risks"]) == 1
        assert adr["policy_references"] == ["POL-ARCH-01"]

        # Explicit architect approval
        approve_res = client.post(
            f"/sessions/{session_id}/approve",
            json={
                "user_id": "architect_1",
                "filename": "adr.md",
                "approved_by": "lead-architect",
                "comment": "Looks good.",
            },
        )
        assert approve_res.status_code == 200
        approve_data = approve_res.json()
        assert approve_data["session_status"] == "completed"
        assert approve_data["hitl_approved"] is True
        assert approve_data["published_artifact"]["filename"] == "adr.md"
        assert approve_data["published_artifact"]["version"] == 0


def test_web_ui_backing_api_error_envelopes(tmp_path: Path) -> None:
    app = create_app(settings=_make_settings(tmp_path), model=_WebUiFakeLlm())

    with TestClient(app) as client:
        bad_proposal = client.post(
            "/sessions",
            json={"proposal_text": "   ", "stream": True},
        )
        assert bad_proposal.status_code == 422
        assert bad_proposal.json()["code"] == "invalid_proposal"

        missing_approve = client.post(
            "/sessions/nonexistent-session/approve",
            json={"user_id": "default_user", "filename": "adr.md"},
        )
        assert missing_approve.status_code == 404
        assert missing_approve.json()["code"] == "session_not_found"


def test_web_ui_contains_history_download_and_diff_controls(tmp_path: Path) -> None:
    app = create_app(settings=_make_settings(tmp_path), model=_WebUiFakeLlm())
    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 200
    html = response.text
    for marker in (
        'id="history-list"',
        'id="refresh-history-btn"',
        'id="download-artifact-link"',
        'id="version-from-select"',
        'id="version-to-select"',
        'id="compare-versions-btn"',
        'id="diff-output"',
        "/sessions?",
        "list_versions",
    ):
        assert marker in html
    assert "innerHTML" not in html


def test_session_history_and_versioned_artifact_download(tmp_path: Path) -> None:
    import asyncio

    from google.adk.events import Event, EventActions

    from archguard.runner import create_session_service

    settings = _make_settings(tmp_path)
    session_service = create_session_service(settings=settings)
    app = create_app(
        settings=settings,
        session_service=session_service,
        model=_WebUiFakeLlm(),
    )

    with TestClient(app) as client:
        for sid, proposal in (
            ("sess-hist-1", "Proposal one with sensitive-raw-token-abc."),
            ("sess-hist-2", "Proposal two for history listing."),
        ):
            res = client.post(
                "/sessions",
                json={
                    "session_id": sid,
                    "user_id": "architect_hist",
                    "proposal_text": proposal,
                    "stream": False,
                },
            )
            assert res.status_code == 200

        history_res = client.get("/sessions", params={"user_id": "architect_hist"})
        assert history_res.status_code == 200
        history_data = history_res.json()
        assert history_data["user_id"] == "architect_hist"
        listed_ids = {item["session_id"] for item in history_data["sessions"]}
        assert listed_ids == {"sess-hist-1", "sess-hist-2"}
        timestamps = [float(item["last_update_time"] or 0.0) for item in history_data["sessions"]]
        assert timestamps == sorted(timestamps, reverse=True)
        by_id = {item["session_id"]: item for item in history_data["sessions"]}
        assert by_id["sess-hist-1"]["session_status"] == "awaiting_hitl"
        assert by_id["sess-hist-1"]["hitl_approved"] is False
        assert by_id["sess-hist-1"]["has_adr_draft"] is True
        assert by_id["sess-hist-1"]["adr_title"] == _xss_sample_adr().title
        assert by_id["sess-hist-1"]["published_artifact"] is None
        # INV-1: raw proposal text must not leak in session summary listing
        assert "sensitive-raw-token-abc" not in history_res.text

        other_history = client.get("/sessions", params={"user_id": "other_user"})
        assert other_history.status_code == 200
        assert other_history.json()["sessions"] == []

        # Publish version 0
        approve_v0 = client.post(
            "/sessions/sess-hist-1/approve",
            json={"user_id": "architect_hist", "filename": "adr.md"},
        )
        assert approve_v0.status_code == 200
        assert approve_v0.json()["published_artifact"]["version"] == 0

        # Update adr_draft in session state and publish version 1
        session = client.get("/sessions/sess-hist-1", params={"user_id": "architect_hist"}).json()
        updated_adr = dict(session["adr_draft"])
        updated_adr["title"] = "ADR-002: Updated Event-Driven Payments"
        updated_adr["decision"] = "Adopt outbox pattern with idempotency keys."

        async def _update_adr() -> None:
            adk_session = await session_service.get_session(
                app_name="archguard",
                user_id="architect_hist",
                session_id="sess-hist-1",
            )
            assert adk_session is not None
            await session_service.append_event(
                session=adk_session,
                event=Event(
                    invocation_id="update-adr-v1",
                    author="user",
                    actions=EventActions(state_delta={"adr_draft": updated_adr}),
                ),
            )

        asyncio.run(_update_adr())

        approve_v1 = client.post(
            "/sessions/sess-hist-1/approve",
            json={"user_id": "architect_hist", "filename": "adr.md"},
        )
        assert approve_v1.status_code == 200
        assert approve_v1.json()["published_artifact"]["version"] == 1

        # List versions
        versions_res = client.get(
            "/sessions/sess-hist-1/artifact",
            params={"user_id": "architect_hist", "list_versions": "true"},
        )
        assert versions_res.status_code == 200
        assert versions_res.json()["versions"] == [0, 1]

        # Download version 0 and version 1
        v0_res = client.get(
            "/sessions/sess-hist-1/artifact",
            params={"user_id": "architect_hist", "version": 0},
        )
        assert v0_res.status_code == 200
        assert "text/markdown" in v0_res.headers["content-type"]
        assert 'filename="adr.md"' in v0_res.headers["content-disposition"]
        assert "ADR-UI-01:" in v0_res.text

        v1_res = client.get(
            "/sessions/sess-hist-1/artifact",
            params={"user_id": "architect_hist", "version": 1},
        )
        assert v1_res.status_code == 200
        assert v1_res.headers["x-artifact-filename"] == "adr.md"
        assert v1_res.headers["x-artifact-versions"] == "0,1"
        assert "ADR-002: Updated Event-Driven Payments" in v1_res.text
        assert v0_res.text != v1_res.text

        # Default version returns latest (v1)
        latest_res = client.get(
            "/sessions/sess-hist-1/artifact",
            params={"user_id": "architect_hist"},
        )
        assert latest_res.status_code == 200
        assert latest_res.text == v1_res.text

        # Re-query GET /sessions after approval to verify completed summary fields
        post_history = client.get("/sessions", params={"user_id": "architect_hist"}).json()
        post_by_id = {item["session_id"]: item for item in post_history["sessions"]}
        assert post_by_id["sess-hist-1"]["session_status"] == "completed"
        assert post_by_id["sess-hist-1"]["hitl_approved"] is True
        assert post_by_id["sess-hist-1"]["published_artifact"] == {
            "filename": "adr.md",
            "version": 1,
        }

        # Custom filename fallback from published_artifact when ?filename is omitted
        custom_approve = client.post(
            "/sessions/sess-hist-2/approve",
            json={"user_id": "architect_hist", "filename": "custom-adr.md"},
        )
        assert custom_approve.status_code == 200
        custom_versions = client.get(
            "/sessions/sess-hist-2/artifact",
            params={"user_id": "architect_hist", "list_versions": "true"},
        )
        assert custom_versions.status_code == 200
        assert custom_versions.json()["filename"] == "custom-adr.md"
        custom_download = client.get(
            "/sessions/sess-hist-2/artifact",
            params={"user_id": "architect_hist"},
        )
        assert custom_download.status_code == 200
        assert 'filename="custom-adr.md"' in custom_download.headers["content-disposition"]


def test_session_history_and_artifact_error_envelopes(tmp_path: Path) -> None:
    import asyncio

    from archguard.runner import create_artifact_service

    settings = _make_settings(tmp_path)
    artifact_service = create_artifact_service(settings=settings)
    app = create_app(
        settings=settings,
        artifact_service=artifact_service,
        model=_WebUiFakeLlm(),
    )

    with TestClient(app) as client:
        blank_list_user = client.get("/sessions", params={"user_id": "   "})
        assert blank_list_user.status_code == 422
        assert blank_list_user.json()["code"] == "invalid_user_id"

        blank_art_user = client.get("/sessions/sess-no-art/artifact", params={"user_id": "   "})
        assert blank_art_user.status_code == 422
        assert blank_art_user.json()["code"] == "invalid_user_id"

        missing_sess = client.get("/sessions/no-such-session/artifact")
        assert missing_sess.status_code == 404
        assert missing_sess.json()["code"] == "session_not_found"

        created = client.post(
            "/sessions",
            json={
                "session_id": "sess-no-art",
                "user_id": "architect_err",
                "proposal_text": "Proposal without published artifact.",
                "stream": False,
            },
        )
        assert created.status_code == 200

        missing_art = client.get(
            "/sessions/sess-no-art/artifact",
            params={"user_id": "architect_err"},
        )
        assert missing_art.status_code == 404
        assert missing_art.json()["code"] == "artifact_not_found"

        bad_filename = client.get(
            "/sessions/sess-no-art/artifact",
            params={"user_id": "architect_err", "filename": "../secret.md"},
        )
        assert bad_filename.status_code == 422
        assert bad_filename.json()["code"] == "invalid_filename"

        quoted_filename = client.get(
            "/sessions/sess-no-art/artifact",
            params={"user_id": "architect_err", "filename": 'adr".md'},
        )
        assert quoted_filename.status_code == 422
        assert quoted_filename.json()["code"] == "invalid_filename"

        unicode_filename = client.get(
            "/sessions/sess-no-art/artifact",
            params={"user_id": "architect_err", "filename": "adr\u2014v1.md"},
        )
        assert unicode_filename.status_code == 422
        assert unicode_filename.json()["code"] == "invalid_filename"

        approve_res = client.post(
            "/sessions/sess-no-art/approve",
            json={"user_id": "architect_err", "filename": "adr.md"},
        )
        assert approve_res.status_code == 200

        missing_ver = client.get(
            "/sessions/sess-no-art/artifact",
            params={"user_id": "architect_err", "version": 99},
        )
        assert missing_ver.status_code == 404
        assert missing_ver.json()["code"] == "artifact_version_not_found"

        async def _save_invalid_utf8() -> None:
            await artifact_service.save_artifact(
                app_name="archguard",
                user_id="architect_err",
                session_id="sess-no-art",
                filename="bad-bytes.md",
                artifact=types.Part(
                    inline_data=types.Blob(mime_type="text/markdown", data=b"\xff\xfe\xfd")
                ),
            )

        asyncio.run(_save_invalid_utf8())
        invalid_utf8 = client.get(
            "/sessions/sess-no-art/artifact",
            params={"user_id": "architect_err", "filename": "bad-bytes.md"},
        )
        assert invalid_utf8.status_code == 422
        assert invalid_utf8.json()["code"] == "invalid_artifact_encoding"


def test_web_ui_js_history_and_diff_runtime(tmp_path: Path) -> None:
    node_bin = shutil.which("node")
    if node_bin is None:
        pytest.skip("node executable not available for JS runtime check")

    app = create_app(settings=_make_settings(tmp_path), model=_WebUiFakeLlm())
    with TestClient(app) as client:
        html = client.get("/").text

    match = re.search(r"<script>([\s\S]*?)</script>", html)
    assert match is not None
    script_src = match.group(1)

    harness = """
const assert = require("node:assert/strict");
const elements = new Map();
class ClassList {
  constructor() { this.set = new Set(); }
  add(c) { this.set.add(c); }
  remove(c) { this.set.delete(c); }
  contains(c) { return this.set.has(c); }
}
class FakeEl {
  constructor(tag, id) {
    this.tagName = tag;
    this.id = id || "";
    this.children = [];
    this.listeners = {};
    this.classList = new ClassList();
    this.textContent = "";
    this.value = "";
    this.disabled = false;
    this.href = "";
    this.style = {};
    this.attrs = {};
  }
  appendChild(child) { this.children.push(child); return child; }
  replaceChildren(...items) { this.children = [...items]; }
  addEventListener(ev, fn) { (this.listeners[ev] ||= []).push(fn); }
  setAttribute(k, v) { this.attrs[k] = v; }
  async click() {
    for (const fn of (this.listeners.click || [])) { await fn({ preventDefault() {} }); }
  }
}
const document = {
  getElementById(id) {
    if (!elements.has(id)) {
      const el = new FakeEl("div", id);
      if (id === "user-id") el.value = "default_user";
      elements.set(id, el);
    }
    return elements.get(id);
  },
  createElement(tag) { return new FakeEl(tag); },
};
const fetch = async (url) => {
  if (url.startsWith("/sessions?")) {
    return {
      ok: true,
      json: async () => ({
        user_id: "default_user",
        sessions: [{
          session_id: "sess-js-1",
          user_id: "architect_js",
          session_status: "completed",
          adr_title: "<script>alert(1)</script> Payments",
        }],
      }),
    };
  }
  if (url.startsWith("/sessions/sess-js-1?")) {
    return {
      ok: true,
      json: async () => ({
        session_id: "sess-js-1",
        session_status: "completed",
        hitl_approved: true,
        adr_draft: {
          title: "ADR-JS",
          status: "Accepted",
          context: "ctx",
          decision: "dec",
          consequences: ["c1"],
          alternatives_considered: [],
          risks: [],
          policy_references: ["POL-1"],
          open_questions: [],
        },
        published_artifact: { filename: "adr.md", version: 1 },
      }),
    };
  }
  if (url.includes("list_versions=true")) {
    return { ok: true, json: async () => ({ versions: [0, 1] }) };
  }
  if (url.includes("version=0")) {
    return { ok: true, text: async () => "# ADR\\nOld line\\nShared" };
  }
  if (url.includes("version=1")) {
    return { ok: true, text: async () => "# ADR\\nNew line\\nShared" };
  }
  throw new Error("Unexpected URL: " + url);
};
(async () => {
  eval(process.env.UI_SCRIPT);
  await new Promise((r) => setTimeout(r, 30));
  const historyList = document.getElementById("history-list");
  assert.equal(historyList.children.length, 1);
  const histBtn = historyList.children[0].children[0];
  assert.equal(histBtn.children[0].textContent, "sess-js-1 — <script>alert(1)</script> Payments");
  await histBtn.click();
  await new Promise((r) => setTimeout(r, 30));
  assert.equal(document.getElementById("submit-error").textContent, "");
  assert.equal(document.getElementById("diff-error").textContent, "");
  assert.equal(document.getElementById("user-id").value, "architect_js");
  assert.equal(document.getElementById("version-from-select").value, "0");
  assert.equal(document.getElementById("version-to-select").value, "1");
  assert.equal(document.getElementById("compare-versions-btn").disabled, false);
  assert.ok(document.getElementById("download-artifact-link").href.includes("/sessions/sess-js-1/artifact?"));
  await document.getElementById("compare-versions-btn").click();
  const diffLines = document.getElementById("diff-output").children.map((c) => c.textContent);
  assert.deepEqual(diffLines, ["  # ADR", "- Old line", "+ New line", "  Shared"]);
})();
"""
    proc = subprocess.run(
        [node_bin, "-e", harness],
        env={**os.environ, "UI_SCRIPT": script_src},
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"JS runtime test failed:\n{proc.stderr}\n{proc.stdout}"
