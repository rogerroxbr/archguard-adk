"""Offline tests for the ArchGuard Web UI and its backing REST/SSE endpoints."""

import json
from collections.abc import AsyncGenerator
from pathlib import Path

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
