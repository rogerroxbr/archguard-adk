"""Offline P0/P1 tests for HITL approval gate, ArtifactService, and FastAPI SSE API."""

from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from google.adk.events import Event, EventActions
from google.adk.models import LlmRequest, LlmResponse
from google.adk.models.base_llm import BaseLlm
from google.genai import types
from pydantic import Field

from archguard.agent import build_adr_publisher_agent
from archguard.api.app import create_app
from archguard.callbacks.hitl_gate import require_architect_approval
from archguard.callbacks.pii_guardrail import redact_pii_before_model
from archguard.config import ArchGuardSettings
from archguard.runner import create_artifact_service, create_runner, create_session_service
from archguard.schemas import (
    ADRDocument,
    ADRRisk,
    CriticVerdict,
    ProposalSpec,
    ReviewFinding,
    SpecialistReview,
)
from archguard.tools.adr_publisher import publish_adr_artifact


def _sample_adr() -> ADRDocument:
    return ADRDocument(
        title="ADR-001: Event-Driven Payments",
        status="Proposed",
        context="Async queue intake with transactional outbox.",
        decision="Use outbox pattern with idempotent consumers.",
        consequences=["Higher resilience during broker restarts."],
        alternatives_considered=["Synchronous REST fan-out"],
        risks=[
            ADRRisk(
                severity="P1",
                title="Outbox lag",
                description="Queue backlog under peak traffic.",
                mitigation="Autoscale consumers and alert on lag.",
                sources=["POL-ARCH-01"],
            )
        ],
        policy_references=["POL-ARCH-01"],
        open_questions=[],
    )


class _HitlWorkflowFakeLlm(BaseLlm):
    """Fake BaseLlm supporting full pipeline + function calling for publish_adr_artifact."""

    model: str = "fake-hitl-llm"
    captured_requests: list[LlmRequest] = Field(default_factory=list)
    tool_calls_made: int = 0

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse]:
        del stream
        self.captured_requests.append(llm_request)
        sys_instruction = str(getattr(llm_request.config, "system_instruction", "") or "")

        if "publicador de ADR" in sys_instruction:
            last_parts = (llm_request.contents[-1].parts or []) if llm_request.contents else []
            has_tool_response = any(part.function_response is not None for part in last_parts)
            if not has_tool_response:
                self.tool_calls_made += 1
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
                    parts=[types.Part.from_text(text="ADR publisher step finished.")],
                )
            )
            return

        if "Arquitetura de Sistemas" in sys_instruction:
            review = SpecialistReview(
                specialist="architecture",
                summary="Architecture review completed.",
                findings=[
                    ReviewFinding(
                        severity="P1",
                        title="Outbox lag",
                        description="Queue backlog risk.",
                        recommendation="Autoscale workers.",
                        policy_references=["POL-ARCH-01"],
                    )
                ],
                policy_references=["POL-ARCH-01"],
            )
            text = review.model_dump_json()
        elif "Segurança e Conformidade" in sys_instruction:
            review = SpecialistReview(
                specialist="security_compliance",
                summary="Security review completed.",
                policy_references=["POL-SEC-01"],
            )
            text = review.model_dump_json()
        elif "revisor especialista de FinOps" in sys_instruction:
            review = SpecialistReview(
                specialist="finops",
                summary="FinOps review completed.",
                policy_references=["POL-FIN-01"],
            )
            text = review.model_dump_json()
        elif "redator de ADR" in sys_instruction:
            text = _sample_adr().model_dump_json()
        elif "Quality Gate Critic" in sys_instruction:
            text = CriticVerdict(
                approved=True,
                summary="All P0/P1 risks are grounded.",
            ).model_dump_json()
        else:
            text = ProposalSpec(
                title="Event-Driven Payments",
                summary="Async queue intake.",
                components=["api-gateway", "payments-worker"],
                data_flows=["client -> api-gateway -> queue -> payments-worker"],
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
        chroma_persist_dir=(tmp_path / "chroma").as_posix(),
    )


async def test_hitl_gate_blocks_unapproved_publish_and_writes_zero_artifacts(
    tmp_path: Path,
) -> None:
    settings = _make_settings(tmp_path)
    session_service = create_session_service(settings=settings)
    artifact_service = create_artifact_service(settings=settings)
    fake_llm = _HitlWorkflowFakeLlm()
    publisher_agent = build_adr_publisher_agent(settings=settings, model=fake_llm)

    assert publisher_agent.before_model_callback is redact_pii_before_model
    assert publisher_agent.before_tool_callback is require_architect_approval

    try:
        session = await session_service.create_session(
            app_name="archguard",
            user_id="user-1",
            session_id="sess-unapproved-001",
            state={"adr_draft": _sample_adr().model_dump(), "hitl_approved": False},
        )
        assert session is not None

        runner = create_runner(
            agent=publisher_agent,
            session_service=session_service,
            artifact_service=artifact_service,
            settings=settings,
        )
        msg = types.Content(
            role="user",
            parts=[types.Part.from_text(text="Publish ADR for CPF 123.456.789-01.")],
        )
        events = [
            ev
            async for ev in runner.run_async(
                user_id="user-1",
                session_id="sess-unapproved-001",
                new_message=msg,
            )
        ]

        assert fake_llm.tool_calls_made == 1
        sent_text = " ".join(
            part.text
            for req in fake_llm.captured_requests
            for content in req.contents
            for part in (content.parts or [])
            if part.text
        )
        assert "123.456.789-01" not in sent_text

        tool_responses = [
            part.function_response.response
            for ev in events
            if ev.content and ev.content.parts
            for part in ev.content.parts
            if part.function_response is not None
        ]
        assert len(tool_responses) == 1
        assert tool_responses[0]["status"] == "blocked"
        assert tool_responses[0]["code"] == "hitl_approval_required"
        assert tool_responses[0]["session_status"] == "awaiting_hitl"

        updated = await session_service.get_session(
            app_name="archguard",
            user_id="user-1",
            session_id="sess-unapproved-001",
        )
        assert updated is not None
        assert updated.state["session_status"] == "awaiting_hitl"
        assert "published_artifact" not in updated.state

        artifacts = await artifact_service.list_artifact_keys(
            app_name="archguard",
            user_id="user-1",
            session_id="sess-unapproved-001",
        )
        assert artifacts == []
    finally:
        await session_service.db_engine.dispose()


async def test_publish_adr_artifact_direct_call_enforces_inv2() -> None:
    class _FakeToolContext:
        def __init__(self, state: dict[str, Any]) -> None:
            self.state = state

    ctx = _FakeToolContext(state={"adr_draft": _sample_adr().model_dump()})
    with pytest.raises(PermissionError, match="INV-2"):
        await publish_adr_artifact(ctx)  # type: ignore[arg-type]


def test_fastapi_sse_stream_error_envelopes_and_hitl_approve_versioning(
    tmp_path: Path,
) -> None:
    settings = _make_settings(tmp_path)
    fake_llm = _HitlWorkflowFakeLlm()
    app = create_app(settings=settings, model=fake_llm)

    with TestClient(app) as client:
        health_resp = client.get("/health")
        assert health_resp.status_code == 200
        assert health_resp.json()["status"] == "ok"

        invalid_resp = client.post("/sessions", json={"proposal_text": "   "})
        assert invalid_resp.status_code == 422
        invalid_body = invalid_resp.json()
        assert invalid_body["code"] == "invalid_proposal"
        assert "message" in invalid_body
        assert "session_id" in invalid_body
        assert "details" in invalid_body

        missing_resp = client.get("/sessions/non-existent-id")
        assert missing_resp.status_code == 404
        assert missing_resp.json()["code"] == "session_not_found"
        assert missing_resp.json()["session_id"] == "non-existent-id"

        missing_approve = client.post("/sessions/non-existent-id/approve")
        assert missing_approve.status_code == 404
        assert missing_approve.json()["code"] == "session_not_found"

        with client.stream(
            "POST",
            "/sessions",
            json={
                "session_id": "sess-api-001",
                "user_id": "architect-1",
                "proposal_text": "Proposal for payments gateway. Contact: owner@corp.com",
            },
        ) as sse_resp:
            assert sse_resp.status_code == 200
            assert sse_resp.headers["content-type"].startswith("text/event-stream")
            sse_payload = "".join(sse_resp.iter_text())

        assert "event: session_started" in sse_payload
        assert "event: stage" in sse_payload
        assert "event: completed" in sse_payload
        assert "owner@corp.com" not in sse_payload

        get_resp = client.get("/sessions/sess-api-001", params={"user_id": "architect-1"})
        assert get_resp.status_code == 200
        session_json = get_resp.json()
        assert session_json["session_status"] == "awaiting_hitl"
        assert session_json["hitl_approved"] is False
        assert session_json["has_adr_draft"] is True

        approve_resp = client.post(
            "/sessions/sess-api-001/approve",
            json={"user_id": "architect-1", "filename": "adr.md", "approved_by": "lead-arch"},
        )
        assert approve_resp.status_code == 200
        approve_json = approve_resp.json()
        assert approve_json["hitl_approved"] is True
        assert approve_json["session_status"] == "completed"
        assert approve_json["published_artifact"] == {"filename": "adr.md", "version": 0}

        reapprove_resp = client.post(
            "/sessions/sess-api-001/approve",
            json={"user_id": "architect-1", "filename": "adr.md"},
        )
        assert reapprove_resp.status_code == 200
        assert reapprove_resp.json()["published_artifact"] == {"filename": "adr.md", "version": 1}

        duplicate_resp = client.post(
            "/sessions",
            json={
                "session_id": "sess-api-001",
                "user_id": "architect-1",
                "proposal_text": "Duplicate session attempt.",
            },
        )
        assert duplicate_resp.status_code == 409
        duplicate_json = duplicate_resp.json()
        assert duplicate_json["code"] == "session_already_exists"
        assert duplicate_json["session_id"] == "sess-api-001"


async def test_approve_returns_502_when_publisher_does_not_persist_artifact(
    tmp_path: Path,
) -> None:
    class _NoToolCallLlm(BaseLlm):
        model: str = "fake-no-tool"

        async def generate_content_async(
            self, llm_request: LlmRequest, stream: bool = False
        ) -> AsyncGenerator[LlmResponse]:
            del llm_request, stream
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text="Skipped tool call.")],
                )
            )

    settings = _make_settings(tmp_path)
    session_service = create_session_service(settings=settings)
    artifact_service = create_artifact_service(settings=settings)

    try:
        await session_service.create_session(
            app_name="archguard",
            user_id="architect-1",
            session_id="sess-no-publish",
            state={"adr_draft": _sample_adr().model_dump()},
        )
        app = create_app(
            settings=settings,
            session_service=session_service,
            artifact_service=artifact_service,
            model=_NoToolCallLlm(),
        )
        with TestClient(app) as client:
            resp = client.post(
                "/sessions/sess-no-publish/approve",
                json={"user_id": "architect-1", "filename": "custom-adr.md"},
            )
            assert resp.status_code == 502
            body = resp.json()
            assert body["code"] == "publish_failed"
            assert body["session_id"] == "sess-no-publish"
    finally:
        await session_service.db_engine.dispose()


def test_sse_stream_emits_error_event_when_runner_raises(tmp_path: Path) -> None:
    class _FailingLlm(BaseLlm):
        model: str = "fake-failing-llm"

        async def generate_content_async(
            self, llm_request: LlmRequest, stream: bool = False
        ) -> AsyncGenerator[LlmResponse]:
            del llm_request, stream
            raise RuntimeError("Simulated LLM outage")
            yield  # pragma: no cover

    settings = _make_settings(tmp_path)
    app = create_app(settings=settings, model=_FailingLlm())

    with TestClient(app) as client:
        with client.stream(
            "POST",
            "/sessions",
            json={"session_id": "sess-stream-fail", "proposal_text": "Valid proposal text."},
        ) as sse_resp:
            assert sse_resp.status_code == 200
            assert sse_resp.headers.get("cache-control") == "no-cache"
            assert sse_resp.headers.get("x-accel-buffering") == "no"
            sse_payload = "".join(sse_resp.iter_text())

        assert "event: session_started" in sse_payload
        assert "event: error" in sse_payload
        assert '"code": "stream_error"' in sse_payload
        assert '"error_type": "RuntimeError"' in sse_payload
        assert "event: completed" not in sse_payload

        nonstream_err = client.post(
            "/sessions",
            json={
                "session_id": "sess-nonstream-fail",
                "proposal_text": "Valid proposal text.",
                "stream": False,
            },
        )
        assert nonstream_err.status_code == 500
        err_body = nonstream_err.json()
        assert err_body["code"] == "audit_failed"
        assert err_body["details"] == {"error_type": "RuntimeError"}


def test_approve_returns_502_with_error_type_when_publisher_raises(tmp_path: Path) -> None:
    class _FailingPublisherLlm(BaseLlm):
        model: str = "fake-fail-pub"

        async def generate_content_async(
            self, llm_request: LlmRequest, stream: bool = False
        ) -> AsyncGenerator[LlmResponse]:
            del llm_request, stream
            raise ValueError("Publisher model crash")
            yield  # pragma: no cover

    settings = _make_settings(tmp_path)
    app = create_app(
        settings=settings,
        model=_HitlWorkflowFakeLlm(),
        publisher_agent_factory=lambda: build_adr_publisher_agent(
            settings=settings,
            model=_FailingPublisherLlm(),
        ),
    )
    with TestClient(app) as client:
        create_resp = client.post(
            "/sessions",
            json={
                "session_id": "sess-pub-crash",
                "user_id": "architect-1",
                "proposal_text": "Proposal text.",
                "stream": False,
            },
        )
        assert create_resp.status_code == 200

        approve_resp = client.post(
            "/sessions/sess-pub-crash/approve",
            json={"user_id": "architect-1"},
        )
        assert approve_resp.status_code == 502
        body = approve_resp.json()
        assert body["code"] == "publish_failed"
        assert body["details"] == {"error_type": "ValueError"}


async def test_approve_returns_409_when_adr_draft_missing(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    session_service = create_session_service(settings=settings)
    artifact_service = create_artifact_service(settings=settings)
    fake_llm = _HitlWorkflowFakeLlm()

    try:
        session = await session_service.create_session(
            app_name="archguard",
            user_id="architect-1",
            session_id="sess-no-draft",
        )
        await session_service.append_event(
            session=session,
            event=Event(
                invocation_id="init-1",
                author="user",
                actions=EventActions(state_delta={"session_status": "in_progress"}),
            ),
        )
        app = create_app(
            settings=settings,
            session_service=session_service,
            artifact_service=artifact_service,
            model=fake_llm,
        )
        with TestClient(app) as client:
            resp = client.post(
                "/sessions/sess-no-draft/approve",
                json={"user_id": "architect-1"},
            )
            assert resp.status_code == 409
            body = resp.json()
            assert body["code"] == "adr_draft_missing"
            assert body["session_id"] == "sess-no-draft"
    finally:
        await session_service.db_engine.dispose()


def test_non_streaming_session_validation_and_custom_filename_content(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    artifact_service = create_artifact_service(settings=settings)
    fake_llm = _HitlWorkflowFakeLlm()
    app = create_app(settings=settings, artifact_service=artifact_service, model=fake_llm)

    with TestClient(app) as client:
        # Non-streaming POST /sessions (stream=False)
        resp = client.post(
            "/sessions",
            json={
                "session_id": "sess-nonstream",
                "user_id": "architect-2",
                "proposal_text": "Non-streaming proposal.",
                "stream": False,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["session_id"] == "sess-nonstream"
        assert body["session_status"] == "awaiting_hitl"
        assert body["hitl_approved"] is False
        assert body["has_adr_draft"] is True

        # Whitespace user_id -> 422 invalid_user_id on GET and POST /approve
        ws_get = client.get("/sessions/sess-nonstream", params={"user_id": "   "})
        assert ws_get.status_code == 422
        assert ws_get.json()["code"] == "invalid_user_id"

        ws_approve = client.post(
            "/sessions/sess-nonstream/approve",
            json={"user_id": "   "},
        )
        assert ws_approve.status_code == 422
        assert ws_approve.json()["code"] == "invalid_user_id"

        # Path traversal filename -> 422 validation_error
        traversal_resp = client.post(
            "/sessions/sess-nonstream/approve",
            json={"user_id": "architect-2", "filename": "../escape.md"},
        )
        assert traversal_resp.status_code == 422
        assert traversal_resp.json()["code"] == "validation_error"

        # Custom filename override via target_artifact_filename when LLM passes default adr.md
        approve_resp = client.post(
            "/sessions/sess-nonstream/approve",
            json={"user_id": "architect-2", "filename": "custom-adr.md"},
        )
        assert approve_resp.status_code == 200
        assert approve_resp.json()["published_artifact"] == {
            "filename": "custom-adr.md",
            "version": 0,
        }

        get_after = client.get("/sessions/sess-nonstream", params={"user_id": "architect-2"})
        assert get_after.status_code == 200
        assert get_after.json()["adr_draft"]["status"] == "Accepted"

    import asyncio

    loaded = asyncio.run(
        artifact_service.load_artifact(
            app_name="archguard",
            user_id="architect-2",
            session_id="sess-nonstream",
            filename="custom-adr.md",
            version=0,
        )
    )
    assert loaded is not None
    assert loaded.inline_data is not None
    assert loaded.inline_data.mime_type == "text/markdown"
    md_text = loaded.inline_data.data.decode("utf-8")
    assert "# ADR-001: Event-Driven Payments" in md_text
    assert "**Status:** Accepted" in md_text


async def test_publish_adr_artifact_rejects_path_traversal_and_handles_none_filename() -> None:
    saved: list[tuple[str, bytes]] = []

    class _FakeToolContext:
        def __init__(self, state: dict[str, Any]) -> None:
            self.state = state

        async def save_artifact(
            self,
            filename: str,
            artifact: types.Part,
            custom_metadata: dict[str, Any] | None = None,
        ) -> int:
            del custom_metadata
            saved.append((filename, artifact.inline_data.data if artifact.inline_data else b""))
            return 0

    ctx_bad = _FakeToolContext(
        state={"hitl_approved": True, "adr_draft": _sample_adr().model_dump()}
    )
    with pytest.raises(ValueError, match="path"):
        await publish_adr_artifact(ctx_bad, filename="../evil.md")  # type: ignore[arg-type]

    ctx_none = _FakeToolContext(
        state={"hitl_approved": True, "adr_draft": _sample_adr().model_dump()}
    )
    res = await publish_adr_artifact(ctx_none, filename=None)  # type: ignore[arg-type]
    assert res["filename"] == "adr.md"
    assert saved[0][0] == "adr.md"


def test_reapprove_rolls_back_and_returns_502_when_llm_skips_publish(tmp_path: Path) -> None:
    class _SkipReapproveLlm(BaseLlm):
        model: str = "fake-skip-reapprove"
        calls: int = 0

        async def generate_content_async(
            self, llm_request: LlmRequest, stream: bool = False
        ) -> AsyncGenerator[LlmResponse]:
            del stream
            self.calls += 1
            last_parts = (llm_request.contents[-1].parts or []) if llm_request.contents else []
            if self.calls == 1 and not any(p.function_response for p in last_parts):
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
                    parts=[types.Part.from_text(text="Skipped tool call.")],
                )
            )

    settings = _make_settings(tmp_path)
    fake_llm = _HitlWorkflowFakeLlm()
    skip_llm = _SkipReapproveLlm()

    app = create_app(
        settings=settings,
        model=fake_llm,
        publisher_agent_factory=lambda: build_adr_publisher_agent(
            settings=settings,
            model=skip_llm,
        ),
    )
    with TestClient(app) as client:
        resp = client.post(
            "/sessions",
            json={
                "session_id": "sess-reapprove-stale",
                "user_id": "architect-1",
                "proposal_text": "Proposal text.",
                "stream": False,
            },
        )
        assert resp.status_code == 200

        first = client.post(
            "/sessions/sess-reapprove-stale/approve",
            json={"user_id": "architect-1"},
        )
        assert first.status_code == 200

        second = client.post(
            "/sessions/sess-reapprove-stale/approve",
            json={"user_id": "architect-1"},
        )
        assert second.status_code == 502
        assert second.json()["code"] == "publish_failed"

        after = client.get("/sessions/sess-reapprove-stale", params={"user_id": "architect-1"})
        assert after.status_code == 200
        assert after.json()["hitl_approved"] is False
        assert after.json()["session_status"] == "publish_failed"
