"""FastAPI application exposing audit submission, SSE streaming, and HITL approval."""

import json
import logging
import uuid
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from google.adk.agents import BaseAgent
from google.adk.artifacts import BaseArtifactService
from google.adk.events import Event, EventActions
from google.adk.sessions import DatabaseSessionService
from google.genai import types
from pydantic import BaseModel, Field, ValidationError, field_validator

from archguard.agent import build_adr_publisher_agent, build_root_agent
from archguard.api.ui import render_web_ui_html
from archguard.config import ArchGuardSettings, get_settings
from archguard.logging import log_event
from archguard.runner import (
    create_artifact_service,
    create_runner,
    create_session_service,
    validate_proposal_input,
)
from archguard.schemas import ADRDocument, validate_state_model

logger = logging.getLogger(__name__)


class ErrorEnvelope(BaseModel):
    """Standardized JSON error response envelope."""

    code: str
    message: str
    session_id: str | None = None
    details: Any = None


class CreateSessionRequest(BaseModel):
    """Payload to start an ArchGuard audit session."""

    proposal_text: str = Field(..., description="Technical proposal text to audit.")
    session_id: str | None = Field(default=None, description="Optional explicit session ID.")
    user_id: str = Field(default="default_user", min_length=1, description="Caller user ID.")
    stream: bool = Field(default=True, description="Stream stage events via SSE when True.")


def _sanitize_artifact_filename(value: str) -> str:
    """Validate and normalize a Latin-1 artifact filename without path separators."""
    stripped = value.strip()
    if (
        not stripped
        or "/" in stripped
        or "\\" in stripped
        or '"' in stripped
        or stripped in {".", ".."}
        or any(ord(ch) < 32 or ord(ch) == 127 or ord(ch) > 255 for ch in stripped)
    ):
        raise ValueError(
            "filename must be a plain Latin-1 file name without path separators."
        )
    return stripped


def _resolve_user_id(user_id: str, *, session_id: str | None = None) -> str:
    """Strip and validate a non-empty user_id, raising 422 _ApiError when blank."""
    resolved = user_id.strip()
    if not resolved:
        raise _ApiError(
            status_code=422,
            code="invalid_user_id",
            message="user_id must not be empty.",
            session_id=session_id,
        )
    return resolved


def _default_session_status(state: dict[str, Any]) -> str:
    """Compute fallback session_status from persisted session state."""
    return "awaiting_hitl" if "adr_draft" in state else "in_progress"


class ApproveSessionRequest(BaseModel):
    """Optional metadata payload for HITL ADR approval."""

    user_id: str = Field(default="default_user", min_length=1, description="Session owner ID.")
    filename: str = Field(default="adr.md", min_length=1, description="Target ADR artifact name.")
    approved_by: str | None = Field(default=None, description="Optional approver identifier.")
    comment: str | None = Field(default=None, description="Optional approval note.")

    @field_validator("filename")
    @classmethod
    def _validate_filename(cls, value: str) -> str:
        return _sanitize_artifact_filename(value)


class _ApiError(Exception):
    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        session_id: str | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.session_id = session_id
        self.details = details


def _format_sse(event_name: str, payload: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload)}\n\n"


def create_app(
    *,
    settings: ArchGuardSettings | None = None,
    session_service: DatabaseSessionService | None = None,
    artifact_service: BaseArtifactService | None = None,
    root_agent_factory: Callable[[], BaseAgent] | None = None,
    publisher_agent_factory: Callable[[], BaseAgent] | None = None,
    model: Any | None = None,
    model_fast: Any | None = None,
    model_reasoning: Any | None = None,
    app_name: str = "archguard",
) -> FastAPI:
    """Create the ArchGuard FastAPI application with configurable ADK dependencies."""
    resolved_settings = settings or get_settings()
    owns_session_service = session_service is None
    resolved_session_service = session_service
    resolved_artifact_service = artifact_service

    def _get_session_service() -> DatabaseSessionService:
        nonlocal resolved_session_service
        if resolved_session_service is None:
            resolved_session_service = create_session_service(settings=resolved_settings)
        return resolved_session_service

    def _get_artifact_service() -> BaseArtifactService:
        nonlocal resolved_artifact_service
        if resolved_artifact_service is None:
            resolved_artifact_service = create_artifact_service(settings=resolved_settings)
        return resolved_artifact_service

    @asynccontextmanager
    async def _lifespan(_: FastAPI) -> AsyncGenerator[None]:
        _get_session_service()
        _get_artifact_service()
        try:
            yield
        finally:
            if (
                owns_session_service
                and resolved_session_service is not None
                and hasattr(resolved_session_service, "db_engine")
            ):
                await resolved_session_service.db_engine.dispose()

    fastapi_app = FastAPI(
        title="ArchGuard ADK API",
        version="0.1.0",
        lifespan=_lifespan,
    )

    @fastapi_app.exception_handler(_ApiError)
    async def _handle_api_error(_: Request, exc: _ApiError) -> JSONResponse:
        envelope = ErrorEnvelope(
            code=exc.code,
            message=exc.message,
            session_id=exc.session_id,
            details=exc.details,
        )
        return JSONResponse(status_code=exc.status_code, content=envelope.model_dump())

    @fastapi_app.exception_handler(RequestValidationError)
    async def _handle_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        envelope = ErrorEnvelope(
            code="validation_error",
            message="Invalid request payload.",
            session_id=request.path_params.get("session_id"),
            details=jsonable_encoder(exc.errors()),
        )
        return JSONResponse(status_code=422, content=envelope.model_dump())

    def _build_root() -> BaseAgent:
        if root_agent_factory is not None:
            return root_agent_factory()
        return build_root_agent(
            settings=resolved_settings,
            model=model,
            model_fast=model_fast,
            model_reasoning=model_reasoning,
        )

    def _build_publisher() -> BaseAgent:
        if publisher_agent_factory is not None:
            return publisher_agent_factory()
        return build_adr_publisher_agent(
            settings=resolved_settings,
            model=model,
            model_fast=model_fast,
        )

    @fastapi_app.get("/", response_class=HTMLResponse)
    async def web_ui() -> HTMLResponse:
        return HTMLResponse(content=render_web_ui_html())

    @fastapi_app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "archguard-adk"}

    @fastapi_app.post("/sessions")
    async def create_audit_session(payload: CreateSessionRequest) -> Any:
        try:
            validated_proposal = validate_proposal_input(payload.proposal_text)
        except ValueError as exc:
            raise _ApiError(
                status_code=422,
                code="invalid_proposal",
                message=str(exc),
                session_id=payload.session_id,
            ) from exc

        explicit_session_id = (payload.session_id or "").strip()
        session_id = explicit_session_id or f"sess-{uuid.uuid4().hex[:12]}"
        user_id = payload.user_id.strip()
        if not user_id:
            raise _ApiError(
                status_code=422,
                code="invalid_user_id",
                message="user_id must not be empty.",
                session_id=session_id,
            )

        active_session_service = _get_session_service()
        active_artifact_service = _get_artifact_service()

        if explicit_session_id:
            existing = await active_session_service.get_session(
                app_name=app_name,
                user_id=user_id,
                session_id=session_id,
            )
            if existing is not None:
                raise _ApiError(
                    status_code=409,
                    code="session_already_exists",
                    message=f"Session '{session_id}' already exists.",
                    session_id=session_id,
                )

        runner = create_runner(
            agent=_build_root(),
            session_service=active_session_service,
            artifact_service=active_artifact_service,
            app_name=app_name,
            settings=resolved_settings,
        )
        content = types.Content(
            role="user",
            parts=[types.Part.from_text(text=validated_proposal)],
        )
        log_event(
            logger,
            "api.session.started",
            session_id=session_id,
            stream=payload.stream,
        )

        if not payload.stream:
            try:
                async for _ in runner.run_async(
                    user_id=user_id,
                    session_id=session_id,
                    new_message=content,
                ):
                    pass
            except Exception as exc:
                log_event(
                    logger,
                    "api.session.failed",
                    level=logging.ERROR,
                    session_id=session_id,
                    stream=False,
                    error_type=type(exc).__name__,
                )
                raise _ApiError(
                    status_code=500,
                    code="audit_failed",
                    message="Audit execution failed.",
                    session_id=session_id,
                    details={"error_type": type(exc).__name__},
                ) from exc
            session = await active_session_service.get_session(
                app_name=app_name,
                user_id=user_id,
                session_id=session_id,
            )
            state = session.state if session is not None else {}
            session_status = state.get("session_status", "awaiting_hitl")
            log_event(
                logger,
                "api.session.completed",
                session_id=session_id,
                stream=False,
                session_status=session_status,
                has_adr_draft="adr_draft" in state,
            )
            return {
                "session_id": session_id,
                "user_id": user_id,
                "session_status": session_status,
                "hitl_approved": state.get("hitl_approved") is True,
                "has_adr_draft": "adr_draft" in state,
            }

        async def _event_stream() -> AsyncGenerator[str]:
            yield _format_sse(
                "session_started",
                {"event": "session_started", "session_id": session_id, "stage": "intake"},
            )
            try:
                async for event in runner.run_async(
                    user_id=user_id,
                    session_id=session_id,
                    new_message=content,
                ):
                    state_keys = (
                        list((event.actions.state_delta or {}).keys()) if event.actions else []
                    )
                    yield _format_sse(
                        "stage",
                        {
                            "event": "stage",
                            "session_id": session_id,
                            "author": event.author,
                            "state_keys": state_keys,
                            "is_final": event.is_final_response(),
                        },
                    )
                session = await active_session_service.get_session(
                    app_name=app_name,
                    user_id=user_id,
                    session_id=session_id,
                )
            except Exception as exc:
                log_event(
                    logger,
                    "api.session.failed",
                    level=logging.ERROR,
                    session_id=session_id,
                    stream=True,
                    error_type=type(exc).__name__,
                )
                yield _format_sse(
                    "error",
                    {
                        "event": "error",
                        "session_id": session_id,
                        "code": "stream_error",
                        "message": "Audit stream failed.",
                        "error_type": type(exc).__name__,
                    },
                )
                return

            state = session.state if session is not None else {}
            session_status = state.get("session_status", "awaiting_hitl")
            log_event(
                logger,
                "api.session.completed",
                session_id=session_id,
                stream=True,
                session_status=session_status,
                has_adr_draft="adr_draft" in state,
            )
            yield _format_sse(
                "completed",
                {
                    "event": "completed",
                    "session_id": session_id,
                    "session_status": session_status,
                    "has_adr_draft": "adr_draft" in state,
                },
            )

        return StreamingResponse(
            _event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @fastapi_app.get("/sessions")
    async def list_audit_sessions(
        user_id: str = Query(default="default_user", min_length=1),
    ) -> dict[str, Any]:
        resolved_user_id = _resolve_user_id(user_id)
        response = await _get_session_service().list_sessions(
            app_name=app_name,
            user_id=resolved_user_id,
        )
        sessions = sorted(
            response.sessions,
            key=lambda item: float(getattr(item, "last_update_time", 0.0) or 0.0),
            reverse=True,
        )
        summaries: list[dict[str, Any]] = []
        for session in sessions:
            state = session.state or {}
            adr_draft = state.get("adr_draft")
            adr_title = adr_draft.get("title") if isinstance(adr_draft, dict) else None
            summaries.append(
                {
                    "session_id": session.id,
                    "user_id": session.user_id,
                    "session_status": state.get(
                        "session_status", _default_session_status(state)
                    ),
                    "hitl_approved": state.get("hitl_approved") is True,
                    "has_adr_draft": "adr_draft" in state,
                    "adr_title": adr_title,
                    "published_artifact": state.get("published_artifact"),
                    "last_update_time": getattr(session, "last_update_time", None),
                }
            )
        return {"user_id": resolved_user_id, "sessions": summaries}

    @fastapi_app.get("/sessions/{session_id}")
    async def get_audit_session(
        session_id: str,
        user_id: str = Query(default="default_user", min_length=1),
    ) -> dict[str, Any]:
        resolved_user_id = _resolve_user_id(user_id, session_id=session_id)
        session = await _get_session_service().get_session(
            app_name=app_name,
            user_id=resolved_user_id,
            session_id=session_id,
        )
        if session is None:
            raise _ApiError(
                status_code=404,
                code="session_not_found",
                message=f"Session '{session_id}' was not found.",
                session_id=session_id,
            )

        return {
            "session_id": session.id,
            "user_id": session.user_id,
            "session_status": session.state.get(
                "session_status", _default_session_status(session.state)
            ),
            "hitl_approved": session.state.get("hitl_approved") is True,
            "has_adr_draft": "adr_draft" in session.state,
            "adr_draft": session.state.get("adr_draft"),
            "published_artifact": session.state.get("published_artifact"),
        }

    @fastapi_app.get("/sessions/{session_id}/artifact")
    async def get_session_artifact(
        session_id: str,
        user_id: str = Query(default="default_user", min_length=1),
        filename: str | None = Query(default=None),
        version: int | None = Query(default=None, ge=0),
        list_versions: bool = Query(default=False),
    ) -> Response:
        resolved_user_id = _resolve_user_id(user_id, session_id=session_id)
        session = await _get_session_service().get_session(
            app_name=app_name,
            user_id=resolved_user_id,
            session_id=session_id,
        )
        if session is None:
            raise _ApiError(
                status_code=404,
                code="session_not_found",
                message=f"Session '{session_id}' was not found.",
                session_id=session_id,
            )

        published_artifact = session.state.get("published_artifact")
        raw_filename = filename
        if raw_filename is None:
            if isinstance(published_artifact, dict) and isinstance(
                published_artifact.get("filename"), str
            ):
                raw_filename = published_artifact["filename"]
            else:
                raw_filename = "adr.md"
        try:
            resolved_filename = _sanitize_artifact_filename(raw_filename)
        except ValueError as exc:
            raise _ApiError(
                status_code=422,
                code="invalid_filename",
                message=str(exc),
                session_id=session_id,
            ) from exc

        active_artifact_service = _get_artifact_service()
        versions = sorted(
            await active_artifact_service.list_versions(
                app_name=app_name,
                user_id=resolved_user_id,
                filename=resolved_filename,
                session_id=session_id,
            )
        )
        if not versions:
            raise _ApiError(
                status_code=404,
                code="artifact_not_found",
                message=f"Artifact '{resolved_filename}' was not found for session '{session_id}'.",
                session_id=session_id,
            )

        if list_versions:
            return JSONResponse(
                content={
                    "session_id": session_id,
                    "user_id": resolved_user_id,
                    "filename": resolved_filename,
                    "versions": versions,
                }
            )

        part = await active_artifact_service.load_artifact(
            app_name=app_name,
            user_id=resolved_user_id,
            filename=resolved_filename,
            session_id=session_id,
            version=version,
        )
        if part is None:
            raise _ApiError(
                status_code=404,
                code="artifact_version_not_found",
                message=(
                    f"Version '{version}' of artifact '{resolved_filename}' "
                    f"was not found for session '{session_id}'."
                ),
                session_id=session_id,
            )

        if part.text is not None:
            markdown_content = part.text
        elif part.inline_data is not None and part.inline_data.data is not None:
            try:
                markdown_content = part.inline_data.data.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise _ApiError(
                    status_code=422,
                    code="invalid_artifact_encoding",
                    message="Artifact is not valid UTF-8.",
                    session_id=session_id,
                ) from exc
        else:
            markdown_content = ""

        return Response(
            content=markdown_content,
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{resolved_filename}"',
                "X-Artifact-Filename": resolved_filename,
                "X-Artifact-Versions": ",".join(str(item) for item in versions),
            },
        )

    @fastapi_app.post("/sessions/{session_id}/approve")
    async def approve_audit_session(
        session_id: str,
        body: ApproveSessionRequest | None = None,
    ) -> dict[str, Any]:
        resolved_body = body or ApproveSessionRequest()
        resolved_user_id = _resolve_user_id(resolved_body.user_id, session_id=session_id)
        active_session_service = _get_session_service()
        active_artifact_service = _get_artifact_service()
        session = await active_session_service.get_session(
            app_name=app_name,
            user_id=resolved_user_id,
            session_id=session_id,
        )
        if session is None:
            raise _ApiError(
                status_code=404,
                code="session_not_found",
                message=f"Session '{session_id}' was not found.",
                session_id=session_id,
            )

        raw_adr = session.state.get("adr_draft")
        if raw_adr is None:
            raise _ApiError(
                status_code=409,
                code="adr_draft_missing",
                message="Session does not have an adr_draft ready for approval.",
                session_id=session_id,
            )

        try:
            validate_state_model(raw_adr, ADRDocument)
        except ValidationError as exc:
            raise _ApiError(
                status_code=409,
                code="invalid_adr_draft",
                message="Session adr_draft failed ADRDocument validation.",
                session_id=session_id,
                details=exc.errors(),
            ) from exc

        prior_artifact = session.state.get("published_artifact")
        state_delta: dict[str, Any] = {
            "hitl_approved": True,
            "target_artifact_filename": resolved_body.filename,
        }
        if resolved_body.approved_by:
            state_delta["hitl_approved_by"] = resolved_body.approved_by
        if resolved_body.comment:
            state_delta["hitl_comment"] = resolved_body.comment

        approval_event = Event(
            invocation_id=f"hitl-approve-{uuid.uuid4().hex[:12]}",
            author="user",
            actions=EventActions(state_delta=state_delta),
        )
        await active_session_service.append_event(session=session, event=approval_event)

        async def _rollback_approval() -> None:
            latest_session = await active_session_service.get_session(
                app_name=app_name,
                user_id=resolved_user_id,
                session_id=session_id,
            )
            if latest_session is None:
                return
            rollback_event = Event(
                invocation_id=f"hitl-rollback-{uuid.uuid4().hex[:12]}",
                author="system",
                actions=EventActions(
                    state_delta={"hitl_approved": False, "session_status": "publish_failed"}
                ),
            )
            await active_session_service.append_event(
                session=latest_session, event=rollback_event
            )

        publisher_runner = create_runner(
            agent=_build_publisher(),
            session_service=active_session_service,
            artifact_service=active_artifact_service,
            app_name=app_name,
            settings=resolved_settings,
        )
        approve_message = types.Content(
            role="user",
            parts=[
                types.Part.from_text(
                    text=f"HITL approved. Publish the ADR artifact as '{resolved_body.filename}'."
                )
            ],
        )
        try:
            async for _ in publisher_runner.run_async(
                user_id=resolved_user_id,
                session_id=session_id,
                new_message=approve_message,
            ):
                pass
        except Exception as exc:
            log_event(
                logger,
                "api.session.approve_failed",
                level=logging.ERROR,
                session_id=session_id,
                error_type=type(exc).__name__,
            )
            await _rollback_approval()
            raise _ApiError(
                status_code=502,
                code="publish_failed",
                message="ADR publisher failed during approval.",
                session_id=session_id,
                details={"error_type": type(exc).__name__},
            ) from exc

        updated_session = await active_session_service.get_session(
            app_name=app_name,
            user_id=resolved_user_id,
            session_id=session_id,
        )
        if updated_session is None:
            raise _ApiError(
                status_code=404,
                code="session_not_found",
                message=f"Session '{session_id}' was not found after approval.",
                session_id=session_id,
            )

        published_artifact = updated_session.state.get("published_artifact")
        if published_artifact is None or (
            prior_artifact is not None and published_artifact == prior_artifact
        ):
            await _rollback_approval()
            raise _ApiError(
                status_code=502,
                code="publish_failed",
                message="ADR publisher did not persist a new artifact.",
                session_id=session_id,
            )

        log_event(
            logger,
            "api.session.approved",
            session_id=session_id,
            filename=published_artifact.get("filename")
            if isinstance(published_artifact, dict)
            else None,
            version=published_artifact.get("version")
            if isinstance(published_artifact, dict)
            else None,
        )
        return {
            "session_id": session_id,
            "session_status": updated_session.state.get("session_status", "awaiting_hitl"),
            "hitl_approved": updated_session.state.get("hitl_approved") is True,
            "published_artifact": published_artifact,
        }

    return fastapi_app


app = create_app()
