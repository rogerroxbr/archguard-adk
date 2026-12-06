"""ADK Runner, SQLite session persistence, input validation, and OTel tracing."""

import time
from pathlib import Path

from google.adk.agents import BaseAgent
from google.adk.artifacts import BaseArtifactService, FileArtifactService
from google.adk.runners import Runner
from google.adk.sessions import DatabaseSessionService, Session
from google.genai import types
from opentelemetry import trace
from pydantic import ValidationError

from archguard.agent import build_intake_agent, build_root_agent
from archguard.config import ArchGuardSettings, get_settings
from archguard.schemas import ProposalSpec

_TRACER = trace.get_tracer("archguard.runner")


def validate_proposal_input(proposal_text: str) -> str:
    """Validate that proposal input is non-empty before invoking any LLM."""
    if not isinstance(proposal_text, str) or not proposal_text.strip():
        raise ValueError("Proposal input must be a non-empty string.")
    return proposal_text


def _validate_identifier(value: str, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string.")
    return value.strip()


def create_session_service(settings: ArchGuardSettings | None = None) -> DatabaseSessionService:
    """Create a DatabaseSessionService backed by the configured database URL."""
    resolved_settings = settings or get_settings()
    try:
        return DatabaseSessionService(db_url=resolved_settings.session_db_url)
    except Exception as exc:
        raise RuntimeError(
            f"Failed to initialize DatabaseSessionService for URL "
            f"'{resolved_settings.session_db_url}': {exc}"
        ) from exc


def create_artifact_service(settings: ArchGuardSettings | None = None) -> FileArtifactService:
    """Create a FileArtifactService backed by the configured artifact directory."""
    resolved_settings = settings or get_settings()
    artifact_path = Path(resolved_settings.artifact_dir)
    artifact_path.mkdir(parents=True, exist_ok=True)
    return FileArtifactService(root_dir=artifact_path)


def create_runner(
    *,
    agent: BaseAgent | None = None,
    session_service: DatabaseSessionService | None = None,
    artifact_service: BaseArtifactService | None = None,
    app_name: str = "archguard",
    settings: ArchGuardSettings | None = None,
) -> Runner:
    """Create an ADK Runner with persistent session and artifact services."""
    resolved_session_service = session_service or create_session_service(settings=settings)
    resolved_artifact_service = artifact_service or create_artifact_service(settings=settings)
    resolved_agent = agent or build_root_agent(settings=settings)
    return Runner(
        app_name=app_name,
        agent=resolved_agent,
        session_service=resolved_session_service,
        artifact_service=resolved_artifact_service,
        auto_create_session=True,
    )


async def run_intake(
    proposal_text: str,
    *,
    session_id: str,
    user_id: str = "default_user",
    app_name: str = "archguard",
    settings: ArchGuardSettings | None = None,
    session_service: DatabaseSessionService | None = None,
    agent: BaseAgent | None = None,
) -> Session:
    """Validate input, execute intake via ADK Runner, and record OTel stage latency."""
    validated_text = validate_proposal_input(proposal_text)
    validated_session_id = _validate_identifier(session_id, "session_id")
    validated_user_id = _validate_identifier(user_id, "user_id")

    owns_session_service = session_service is None
    resolved_session_service = session_service or create_session_service(settings=settings)

    try:
        resolved_agent = agent if agent is not None else build_intake_agent(settings=settings)
        runner = create_runner(
            agent=resolved_agent,
            session_service=resolved_session_service,
            app_name=app_name,
            settings=settings,
        )

        content = types.Content(
            role="user",
            parts=[types.Part.from_text(text=validated_text)],
        )

        start_time = time.perf_counter()
        with _TRACER.start_as_current_span("archguard.intake", record_exception=False) as span:
            span.set_attribute("archguard.stage", "intake")
            span.set_attribute("archguard.session_id", validated_session_id)
            span.set_attribute("archguard.input_length", len(validated_text))

            try:
                async for _ in runner.run_async(
                    user_id=validated_user_id,
                    session_id=validated_session_id,
                    new_message=content,
                ):
                    pass
            finally:
                elapsed_ms = (time.perf_counter() - start_time) * 1000.0
                span.set_attribute("archguard.duration_ms", round(elapsed_ms, 3))

        session = await resolved_session_service.get_session(
            app_name=app_name,
            user_id=validated_user_id,
            session_id=validated_session_id,
        )
        if session is None or "proposal_spec" not in session.state:
            raise RuntimeError("Intake finished without populating Session.state['proposal_spec'].")
        try:
            ProposalSpec.model_validate(session.state["proposal_spec"])
        except ValidationError as exc:
            raise RuntimeError(f"Session.state['proposal_spec'] failed validation: {exc}") from exc
        return session
    finally:
        if owns_session_service and hasattr(resolved_session_service, "db_engine"):
            await resolved_session_service.db_engine.dispose()
