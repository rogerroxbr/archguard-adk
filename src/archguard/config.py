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
        default="gemini-2.5-flash",
        description="Fast capability-tier model ID for intake, FinOps, and critic stages.",
    )
    model_reasoning: str = Field(
        default="gemini-2.5-pro",
        description=(
            "Reasoning capability-tier model ID for architecture, security, and ADR synthesis."
        ),
    )
    session_db_url: str = Field(
        default="sqlite+aiosqlite:///./archguard_sessions.db",
        description="SQLAlchemy database URL for ADK DatabaseSessionService.",
    )

    @field_validator("model_fast", "model_reasoning", "session_db_url")
    @classmethod
    def _must_not_be_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Configuration value must not be empty or whitespace-only.")
        return stripped


def get_settings() -> ArchGuardSettings:
    """Return a fresh ArchGuardSettings instance resolved from the environment."""
    return ArchGuardSettings()
