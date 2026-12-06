"""Application configuration resolved from environment variables."""

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ArchGuardSettings(BaseSettings):
    """Runtime settings for ArchGuard ADK agents and persistence."""

    model_config = SettingsConfigDict(
        env_prefix="ARCHGUARD_",
        env_file=".env",
        extra="ignore",
    )

    model_fast: str = Field(
        default="gemini-3.5-flash-lite",
        description="Fast capability-tier model ID for intake, FinOps, and critic stages.",
    )
    model_reasoning: str = Field(
        default="gemini-3.5-flash-lite",
        description=(
            "Reasoning capability-tier model ID for architecture, security, and ADR synthesis."
        ),
    )
    session_db_url: str = Field(
        default="sqlite+aiosqlite:///./archguard_sessions.db",
        description="SQLAlchemy database URL for ADK DatabaseSessionService.",
    )
    artifact_dir: str = Field(
        default="./.archguard_artifacts",
        description="Directory path for local ADK FileArtifactService storage.",
    )
    chroma_persist_dir: str = Field(
        default="./.archguard_chroma",
        description="Directory path for embedded ChromaDB persistence.",
    )
    chroma_collection_name: str = Field(
        default="archguard_policies",
        description="ChromaDB collection name for internal architecture and security policies.",
    )
    rag_top_k: int = Field(
        default=3,
        ge=1,
        description="Maximum number of policy chunks returned by ChromaDB retrieval.",
    )
    rag_min_score: float = Field(
        default=0.35,
        ge=0.0,
        le=1.0,
        description="Minimum similarity score required to consider local RAG retrieval sufficient.",
    )
    mcp_server_command: str | None = Field(
        default=None,
        description="Optional command to launch a read-only MCP documentation server.",
    )
    mcp_server_args: list[str] = Field(
        default_factory=list,
        description="CLI arguments passed to the optional read-only MCP server.",
    )
    mcp_timeout_seconds: float = Field(
        default=5.0,
        gt=0.0,
        description="Timeout in seconds for read-only MCP fallback queries.",
    )

    @field_validator(
        "model_fast",
        "model_reasoning",
        "session_db_url",
        "artifact_dir",
        "chroma_persist_dir",
        "chroma_collection_name",
    )
    @classmethod
    def _must_not_be_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Configuration value must not be empty or whitespace-only.")
        return stripped

    @field_validator("mcp_server_command")
    @classmethod
    def _normalize_optional_command(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


def get_settings() -> ArchGuardSettings:
    """Return a fresh ArchGuardSettings instance resolved from the environment."""
    return ArchGuardSettings()
