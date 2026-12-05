"""Typed Pydantic v2 contracts stored in ADK Session.state."""

from pydantic import BaseModel, Field, field_validator


class ProposalSpec(BaseModel):
    """Structured technical proposal specification extracted during intake."""

    title: str = Field(..., min_length=1, description="Concise title of the technical proposal.")
    summary: str = Field(..., min_length=1, description="Executive summary of the proposed change.")
    components: list[str] = Field(
        default_factory=list,
        description="Affected or proposed services, modules, and infrastructure components.",
    )
    data_flows: list[str] = Field(
        default_factory=list,
        description="Key data flows, integrations, and trust boundaries described in the proposal.",
    )
    non_functional_requirements: list[str] = Field(
        default_factory=list,
        description="Latency, availability, security, compliance, and cost requirements.",
    )
    constraints: list[str] = Field(
        default_factory=list,
        description="Explicit technical, organizational, or timeline constraints.",
    )
    open_questions: list[str] = Field(
        default_factory=list,
        description="Ambiguities or missing details identified during intake.",
    )

    @field_validator("title", "summary")
    @classmethod
    def _strip_required_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be empty or whitespace-only.")
        return stripped


class PolicyContext(BaseModel):
    """Normative policy context retrieved for the proposal."""

    matched_policies: list[str] = Field(
        default_factory=list,
        description="Relevant internal policy excerpts or rules.",
    )
    sources: list[str] = Field(
        default_factory=list,
        description="Source identifiers or document references for matched policies.",
    )
    mcp_fallback_used: bool = Field(
        default=False,
        description="Whether MCPToolset fallback was used during policy retrieval.",
    )
    open_questions: list[str] = Field(
        default_factory=list,
        description="Gaps recorded when external policy sources were unavailable.",
    )
