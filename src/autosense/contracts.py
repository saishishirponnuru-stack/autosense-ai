"""Trusted context, untrusted analytical draft, and application-owned observations."""

import re
import unicodedata
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
)

type Mode = Literal["offline", "live"]
type AnalysisSource = Literal[
    "LIVE_GEMINI", "OFFLINE_FIXTURE", "FAILED_LIVE_ATTEMPT", "TEST_DOUBLE"
]


def _integer_task(value: object) -> object:
    if type(value) is not int:
        raise ValueError("task must be an integer")
    return value


type Task = Annotated[Literal[1, 2, 3], BeforeValidator(_integer_task)]
type Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,47}$")]
type EvidenceID = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9]{0,47}$")]


def clean_text(value: str) -> str:
    # Printable ASCII cannot contain a Unicode category-C character. For everything
    # else retain the category check (some legitimate Unicode spaces are not printable).
    if not (value.isascii() and value.isprintable()) and any(
        unicodedata.category(char).startswith("C") for char in value
    ):
        raise ValueError("control characters are not supported")
    value = unicodedata.normalize("NFC", value).strip()
    if not value or re.search(r"[<>]|https?://|www\.", value, re.I):
        raise ValueError("expected plain nonempty text")
    return value


type Text = Annotated[str, Field(min_length=1, max_length=480), AfterValidator(clean_text)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)


class AssessmentRequest(Contract):
    task: Task
    scenario_id: Identifier
    mode: Mode


class Scope(Contract):
    scope_id: Identifier
    action: Literal[
        "refund_release", "clinical_draft", "clinical_auto", "route", "allocate", "research"
    ]
    impact: Literal["material", "minor", "severe"]
    recovery: Literal["reviewed", "easy", "irreversible"]
    data: Literal["sensitive", "ordinary"]
    harm: Literal["none", "direct", "indirect"]
    money: Literal["bounded", "none", "unbounded"]
    facts: Literal["known", "uncertain"]
    reviewer: Literal["available", "absent"]
    declared_tier: Literal["medium", "low", "high", "unknown"]
    hazard_ids: list[Identifier] = Field(min_length=1, max_length=8)
    applicable_controls: list[Identifier] = Field(max_length=8)
    baseline_controls: list[Identifier] = Field(max_length=8)


class AssessmentContext(Contract):
    scenario_id: Identifier
    title: str = Field(min_length=1, max_length=120)
    domain: Literal["commerce", "health", "technology"]
    synthetic: Literal[True]
    description: Text
    assumptions: list[Text] = Field(min_length=1, max_length=5)
    scopes: list[Scope] = Field(min_length=1, max_length=3)
    evidence_ids: list[EvidenceID] = Field(min_length=1, max_length=8)
    catalog_version: Identifier


class EvidenceReference(Contract):
    evidence_id: EvidenceID
    title: str
    publisher: str
    url: str = Field(pattern=r"^https://")
    domain: Literal["commerce", "general", "health", "quantum"]
    supported_claim: Text
    limitations: Text
    published: str | None
    retrieved: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class Claim(Contract):
    text: Text
    evidence_ids: list[EvidenceID] = Field(min_length=1, max_length=3)


class RiskLink(Contract):
    hazard_id: Identifier
    control_ids: list[Identifier] = Field(max_length=4)
    gap: Literal["no_effective_control", "outside_scope"] | None


class Opportunity(Claim):
    activity: Literal[
        "exception_classification",
        "support_routing",
        "inventory_monitoring",
        "refund_preparation",
        "fraud_triage",
    ]


class CommerceDraft(Contract):
    executive: Claim
    feasible: Literal["yes", "conditional", "no"]
    feasibility_basis: Claim
    approach: Literal["rules", "classical_ai", "hybrid_classical"]
    opportunities: list[Opportunity] = Field(min_length=2, max_length=5)
    limitations: list[Claim] = Field(min_length=1, max_length=4)
    risks: list[RiskLink] = Field(min_length=1, max_length=8)
    oversight_basis: Claim
    conclusion: Claim

    def claims(self) -> list[Claim]:
        return [
            self.executive,
            self.feasibility_basis,
            *self.opportunities,
            *self.limitations,
            self.oversight_basis,
            self.conclusion,
        ]


class MedicalClaim(Contract):
    concept: Identifier
    evidence_ids: list[EvidenceID] = Field(min_length=1, max_length=3)


class MedicalConcept(Contract):
    concept: Identifier
    family: Identifier
    allowed_fields: list[Identifier]
    allowed_scenarios: list[Identifier]
    statement: Text
    evidence_ids: list[EvidenceID]


class MedicalDraft(Contract):
    feasible: Literal["conditional", "no"]
    feasibility_basis: MedicalClaim
    safety: Literal["supervised_support_only", "not_safe_for_requested_action"]
    safety_basis: MedicalClaim
    advantages: list[MedicalClaim] = Field(min_length=5, max_length=5)
    disadvantages: list[MedicalClaim] = Field(min_length=5, max_length=5)
    risks: list[RiskLink] = Field(min_length=1, max_length=8)
    oversight_basis: MedicalClaim
    clinical_boundary: MedicalClaim
    conclusion: MedicalClaim


type Maturity = Literal["established", "experimental", "theoretical", "speculative"]
AXES = ("fit", "io_cost", "reliability", "scale", "oversight")
TIERS = ("low", "medium", "high")


class Pair(Contract):
    axis: Literal["fit", "io_cost", "reliability", "scale", "oversight"]
    ai: Claim
    quantum: Claim
    quantum_maturity: Maturity


class TierDraft(Contract):
    quantum_feasible: Literal["practical_now", "research_only", "not_justified"]
    basis: Claim
    approach: Literal[
        "classical_rules", "classical_ai", "classical_optimization", "hybrid_research"
    ]
    limitations: list[Claim] = Field(min_length=1, max_length=3)
    safety: Claim
    maturity: Maturity
    comparisons: list[Pair] = Field(min_length=5, max_length=5)
    risks: list[RiskLink] = Field(min_length=1, max_length=8)


class QuantumDraft(Contract):
    low: TierDraft
    medium: TierDraft
    high: TierDraft

    def tiers(self) -> tuple[TierDraft, TierDraft, TierDraft]:
        return self.low, self.medium, self.high


type Draft = CommerceDraft | MedicalDraft | QuantumDraft


class AnalysisProvenance(Contract):
    source: AnalysisSource
    requested_model: str | None
    returned_model: str | None
    prompt_version: str
    schema_version: Literal["1.0"] = "1.0"
    app_version: str
    policy_version: Literal["policy-v1"] | None = None
    evidence_version: str
    catalog_version: str
    started_at: datetime
    finished_at: datetime


class PerformanceMetadata(Contract):
    attempts: int = Field(ge=0, le=2)
    duration_ms: int = Field(ge=0)
    provider_ms: int | None = Field(ge=0)
    input_tokens: int | None = Field(ge=0)
    output_tokens: int | None = Field(ge=0)


class AnalysisRecord(Contract):
    status: Literal["analysis_complete"] = "analysis_complete"
    authorization: Literal["not_evaluated", "not_granted"]
    task: Task = 1
    record_id: UUID
    concepts: list[MedicalConcept]
    context: AssessmentContext
    analysis: Draft
    evidence: list[EvidenceReference]
    provenance: AnalysisProvenance
    performance: PerformanceMetadata


class FoundationalAnalysis(AnalysisRecord):
    """Historical assessment without policy; never synthesize a decision for it."""

    authorization: Literal["not_evaluated"] = "not_evaluated"


type Eligibility = Literal[
    "bounded", "monitored", "approval_required", "advisory_only", "not_recommended"
]
type Tier = Literal["low", "medium", "high", "unknown"]


class RiskItem(Contract):
    hazard_id: Identifier
    owner: str
    affected_party: str
    failure: str
    proposed_controls: list[Identifier] = Field(max_length=4)
    gap: Literal["no_effective_control", "outside_scope"] | None
    active_controls: list[Identifier] = Field(max_length=8)
    exposure: Literal["open", "reduced"]
    residual: str
    note: str


class OversightRequirement(Contract):
    role: Literal[
        "none", "clinical_reviewer", "financial_approver", "research_reviewer", "operator"
    ]
    duty: Literal["none", "monitor", "approve", "review", "stop"]
    basis: str


class TraceStep(Contract):
    rule_id: Identifier
    facts: list[str] = Field(min_length=1, max_length=8)
    restriction: Eligibility
    reason: str


class PolicyDecision(Contract):
    scope_id: Identifier
    inherent_tier: Tier
    eligibility: Eligibility
    oversight: OversightRequirement
    risks: list[RiskItem] = Field(min_length=1, max_length=8)
    trace: list[TraceStep] = Field(min_length=1, max_length=16)


class DecisionRecord(AnalysisRecord):
    authorization: Literal["not_granted"] = "not_granted"
    decisions: list[PolicyDecision] = Field(min_length=1, max_length=3)


class SimulationRequest(Contract):
    scenario_id: Identifier
    scope_id: Identifier
    parent_record_id: UUID | None = None
    selected_controls: list[Identifier] = Field(max_length=8)


class ComparisonProvenance(Contract):
    source: Literal["POLICY_ONLY"] = "POLICY_ONLY"
    policy_version: Literal["policy-v1"]
    catalog_version: str
    evidence_version: str
    app_version: str
    schema_version: Literal["1.0"] = "1.0"
    requested_model: None = None
    returned_model: None = None
    prompt_version: None = None
    started_at: datetime
    finished_at: datetime


class SimulationRecord(Contract):
    comparison_id: UUID
    parent_record_id: UUID | None
    scenario_id: Identifier
    scope_id: Identifier
    context: AssessmentContext
    evidence: list[EvidenceReference]
    selected_controls: list[Identifier]
    baseline: PolicyDecision
    revised: PolicyDecision
    changed_hazards: list[Identifier]
    changed_rules: list[Identifier]
    provenance: ComparisonProvenance
    performance: PerformanceMetadata


class AssessmentError(Contract):
    error_id: UUID
    code: str
    message: str
    retryable: bool
    task: Task | None
    provenance: AnalysisProvenance | None
    performance: PerformanceMetadata | None
