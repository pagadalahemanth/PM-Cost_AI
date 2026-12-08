"""Structured AI input/output schemas."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class VarianceDriverCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    driver_label: str
    component_type: str
    previous_amount: str
    current_amount: str
    delta_amount: str
    price_effect: str | None = None
    quantity_effect: str | None = None
    evidence_source: str


class VarianceExplanationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str
    mapping_code: str
    packaging_material_code: str
    baseline_date: str
    current_date: str
    previous_total_cost: str
    current_total_cost: str
    absolute_delta: str
    percentage_delta: str
    threshold_breached: bool
    recommended_approval_action: Literal[
        "AUTO_APPROVE_ELIGIBLE",
        "L1_L2_REVIEW_REQUIRED",
        "FINANCE_ESCALATION",
    ]
    key_drivers: list[VarianceDriverCitation]
    governance_notes: list[str]
    tool_calls_made: list[str]
    data_gaps: list[str]


class CopilotRunResult(BaseModel):
    explanation: VarianceExplanationResponse
    iterations: int
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float
    guardrail_warnings: list[str] = Field(default_factory=list)


class MonthlyDigestItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mapping_code: str
    packaging_material_code: str
    previous_total_cost: str
    current_total_cost: str
    percentage_delta: str
    approval_action: Literal[
        "AUTO_APPROVE_ELIGIBLE",
        "L1_L2_REVIEW_REQUIRED",
        "FINANCE_ESCALATION",
    ]
    primary_driver: str


class MonthlyDigestResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    baseline_date: str
    current_date: str
    threshold_pct: str
    executive_summary: str = Field(min_length=1)
    breached_count: int = Field(ge=0)
    top_breaches: list[MonthlyDigestItem]
    negotiation_talking_points: list[str]
    governance_reminders: list[str]


class PolicyCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_code: str
    section_heading: str
    relevance_score: str


class CopilotChatResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_uuid: str = Field(min_length=36, max_length=36)
    answer_markdown: str = Field(min_length=1)
    intents_used: list[str]
    policy_citations: list[PolicyCitation]
    numeric_facts: list[str]
    recommended_actions: list[str]
    tool_calls_made: list[str]
    variance_explanation: VarianceExplanationResponse | None = None
    guardrail_warnings: list[str] = Field(default_factory=list)
    iterations: int = Field(ge=1)
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    latency_ms: float = Field(ge=0)
