"""Typed Pydantic v2 contracts stored in ADK Session.state."""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

SeverityLevel = Literal["P0", "P1", "P2", "P3"]
SpecialistDomain = Literal["architecture", "security_compliance", "finops"]
ADRStatus = Literal["Proposed", "Accepted", "Rejected", "Superseded"]


def _strip_non_empty(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("Field must not be empty or whitespace-only.")
    return stripped


NonEmptyStr = Annotated[str, AfterValidator(_strip_non_empty)]


class ProposalSpec(BaseModel):
    """Structured technical proposal specification extracted during intake."""

    title: NonEmptyStr = Field(..., min_length=1, description="Concise title of the proposal.")
    summary: NonEmptyStr = Field(
        ...,
        min_length=1,
        description="Executive summary of the proposed change.",
    )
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
    title: NonEmptyStr = Field(..., min_length=1, description="Concise title of the finding.")
    description: NonEmptyStr = Field(
        ...,
        min_length=1,
        description="Technical rationale and impact of the finding.",
    )
    recommendation: NonEmptyStr = Field(
        ...,
        min_length=1,
        description="Actionable mitigation or architectural adjustment.",
    )
    policy_references: list[str] = Field(
        default_factory=list,
        description="Internal policy IDs or external normative sources supporting this finding.",
    )


class SpecialistReview(BaseModel):
    """Structured review produced by a domain specialist in parallel_review_squad."""

    specialist: SpecialistDomain = Field(
        ...,
        description="Specialist domain identifier: architecture, security_compliance, or finops.",
    )
    summary: NonEmptyStr = Field(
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


class ADRRisk(BaseModel):
    """Risk entry consolidated into the Architecture Decision Record."""

    severity: SeverityLevel = Field(
        ...,
        description="Risk severity: P0 (blocker), P1 (high), P2 (medium), or P3 (low).",
    )
    title: NonEmptyStr = Field(..., min_length=1, description="Concise title of the risk.")
    description: NonEmptyStr = Field(
        ...,
        min_length=1,
        description="Technical impact and likelihood of the risk.",
    )
    mitigation: str = Field(
        default="",
        description="Concrete mitigation plan (mandatory for P0 and P1 risks per INV-5).",
    )
    sources: list[str] = Field(
        default_factory=list,
        description="Retrieved normative sources grounding this risk (mandatory for P0/P1).",
    )


class ADRDocument(BaseModel):
    """Structured Architecture Decision Record produced by adr_writer."""

    title: NonEmptyStr = Field(..., min_length=1, description="Concise title of the ADR.")
    status: ADRStatus = Field(
        default="Proposed",
        description="Lifecycle status of the ADR.",
    )
    context: NonEmptyStr = Field(
        ...,
        min_length=1,
        description="Architectural context, drivers, and normative constraints.",
    )
    decision: NonEmptyStr = Field(
        ...,
        min_length=1,
        description="Consolidated architectural decision.",
    )
    consequences: list[str] = Field(
        default_factory=list,
        description="Expected positive and negative consequences of the decision.",
    )
    alternatives_considered: list[str] = Field(
        default_factory=list,
        description="Alternative options evaluated and why they were not chosen.",
    )
    risks: list[ADRRisk] = Field(
        default_factory=list,
        description="Prioritized risks with mitigations and normative sources.",
    )
    policy_references: list[str] = Field(
        default_factory=list,
        description="Normative policy IDs or sources cited across the ADR.",
    )
    open_questions: list[str] = Field(
        default_factory=list,
        description="Unresolved questions or policy gaps requiring follow-up.",
    )


class CriticVerdict(BaseModel):
    """Quality gate verdict produced by quality_gate_critic."""

    approved: bool = Field(
        ...,
        description="Whether adr_draft satisfies quality and INV-5 grounding criteria.",
    )
    summary: NonEmptyStr = Field(
        ...,
        min_length=1,
        description="Concise rationale for approval or rejection.",
    )
    issues: list[str] = Field(
        default_factory=list,
        description="Specific quality or grounding defects found in adr_draft.",
    )
    ungrounded_risks: list[str] = Field(
        default_factory=list,
        description="P0/P1 risks missing a concrete mitigation or retrieved source.",
    )
    revision_instructions: list[str] = Field(
        default_factory=list,
        description="Actionable instructions for adr_writer on the next iteration.",
    )


def validate_state_model[ModelT: BaseModel](raw: object, model_cls: type[ModelT]) -> ModelT:
    """Validate a raw Session.state value (dict or JSON string) into a Pydantic model."""
    if isinstance(raw, str):
        return model_cls.model_validate_json(raw)
    return model_cls.model_validate(raw)
