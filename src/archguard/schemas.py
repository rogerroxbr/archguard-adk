"""Typed Pydantic v2 contracts stored in ADK Session.state."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

SeverityLevel = Literal["P0", "P1", "P2", "P3"]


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


class ReviewFinding(BaseModel):
    """Single prioritized finding raised by a specialist reviewer."""

    severity: SeverityLevel = Field(
        ...,
        description="Finding severity: P0 (blocker), P1 (high), P2 (medium), or P3 (low).",
    )
    title: str = Field(..., min_length=1, description="Concise title of the finding.")
    description: str = Field(
        ...,
        min_length=1,
        description="Technical rationale and impact of the finding.",
    )
    recommendation: str = Field(
        ...,
        min_length=1,
        description="Actionable mitigation or architectural adjustment.",
    )
    policy_references: list[str] = Field(
        default_factory=list,
        description="Internal policy IDs or external normative sources supporting this finding.",
    )

    @field_validator("title", "description", "recommendation")
    @classmethod
    def _strip_required_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be empty or whitespace-only.")
        return stripped


class SpecialistReview(BaseModel):
    """Structured review produced by a domain specialist in parallel_review_squad."""

    specialist: str = Field(
        ...,
        min_length=1,
        description=(
            "Specialist domain identifier (e.g., architecture, security_compliance, finops)."
        ),
    )
    summary: str = Field(
        ...,
        min_length=1,
        description="Executive summary of the specialist assessment.",
    )
    findings: list[ReviewFinding] = Field(
        default_factory=list,
        description="Prioritized findings (P0-P3) identified during the review.",
    )
    recommendations: list[str] = Field(
        default_factory=list,
        description="High-level recommendations for the proposal and ADR.",
    )
    policy_references: list[str] = Field(
        default_factory=list,
        description="Normative policy IDs or sources cited by the specialist.",
    )
    open_questions: list[str] = Field(
        default_factory=list,
        description="Unresolved questions or missing evidence requiring clarification.",
    )

    @field_validator("specialist", "summary")
    @classmethod
    def _strip_required_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be empty or whitespace-only.")
        return stripped
