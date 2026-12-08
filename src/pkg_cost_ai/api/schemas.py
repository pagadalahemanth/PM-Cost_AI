"""HTTP request and response schemas."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from pkg_cost_ai.ai.schemas import (
    CopilotChatResponse,
    CopilotRunResult,
    MonthlyDigestResponse,
)


class CalculationRunRequest(BaseModel):
    mapping_id: int = Field(gt=0)
    effective_on: date


class CalculationRunResponse(BaseModel):
    calculation_id: int
    total_cost: str


class VarianceDriverResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    driver_key: str
    component_type: str
    label: str
    previous_amount: Decimal
    current_amount: Decimal
    amount_delta: Decimal
    percentage_delta: Decimal | None
    price_effect: Decimal | None
    quantity_effect: Decimal | None
    evidence: dict[str, object]


class VarianceComparisonResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    mapping_id: int
    mapping_code: str
    packaging_material_code: str
    baseline_calculation_id: int
    current_calculation_id: int
    baseline_date: date
    current_date: date
    currency: str
    previous_total_cost: Decimal
    current_total_cost: Decimal
    absolute_delta: Decimal
    percentage_delta: Decimal | None
    threshold_pct: Decimal
    breached_threshold: bool
    recipe_version_changed: bool
    cost_structure_version_changed: bool
    drivers: list[VarianceDriverResponse]


class VarianceBreachScanResponse(BaseModel):
    comparisons: list[VarianceComparisonResponse]


class ExplainVarianceRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    baseline_date: date | None = None
    current_date: date | None = None


class RawMaterialShockRequest(BaseModel):
    material_code: str = Field(min_length=1, max_length=32)
    pct_change: Decimal | None = None
    new_unit_price: Decimal | None = None

    @model_validator(mode="after")
    def require_one_price_change(self) -> "RawMaterialShockRequest":
        if (self.pct_change is None) == (self.new_unit_price is None):
            raise ValueError(
                "Provide exactly one of pct_change or new_unit_price."
            )
        return self


class CostComponentOverrideRequest(BaseModel):
    component_code: str = Field(min_length=1, max_length=32)
    new_value: Decimal = Field(ge=0)


class WhatIfSimulationRequest(BaseModel):
    effective_on: date
    raw_material_shocks: list[RawMaterialShockRequest] = Field(
        default_factory=list,
        max_length=100,
    )
    component_overrides: list[CostComponentOverrideRequest] = Field(
        default_factory=list,
        max_length=100,
    )
    mapping_id: int | None = Field(default=None, gt=0)
    threshold_pct: Decimal = Field(default=Decimal("5.00"), ge=0)
    scenario_name: str = Field(
        default="What-if scenario",
        min_length=1,
        max_length=120,
    )


class CalculatedLineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    line_number: int
    component_type: str
    description_snapshot: str
    quantity: Decimal | None
    unit_of_measure: str | None
    unit_rate: Decimal | None
    amount: Decimal
    recipe_component_id: int | None
    raw_material_price_id: int | None
    cost_structure_component_id: int | None
    line_snapshot: dict[str, Any]


class CalculatedCostResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    mapping_id: int
    recipe_version_id: int
    cost_structure_version_id: int
    effective_on: date
    total_cost: Decimal
    currency: str
    formula_version: str
    input_snapshot: dict[str, Any]
    lines: list[CalculatedLineResponse]


class WhatIfSimulationResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    mapping_id: int
    mapping_code: str
    packaging_material_code: str
    effective_on: date
    currency: str
    baseline_total_cost: Decimal
    simulated_total_cost: Decimal
    absolute_delta: Decimal
    percentage_delta: Decimal | None
    breached_threshold: bool
    baseline_result: CalculatedCostResultResponse
    simulated_result: CalculatedCostResultResponse
    top_drivers: list[VarianceDriverResponse]


class WhatIfSimulationResponse(BaseModel):
    results: list[WhatIfSimulationResultResponse]


class KnowledgeSyncResponse(BaseModel):
    documents_synced: int
    chunks_synced: int


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=3, ge=1, le=10)
    category: Literal["FORMULA", "GOVERNANCE", "SOP"] | None = None


class KnowledgeSearchResponse(BaseModel):
    results: list[dict[str, str]]


class MonthlyDigestRequest(BaseModel):
    baseline_date: date
    current_date: date
    threshold_pct: Decimal = Field(default=Decimal("5.00"), ge=0)


class CopilotChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_uuid: UUID | None = None


class ChatHistoryMessageResponse(BaseModel):
    id: int
    role: str
    content: str
    structured_payload: dict[str, Any] | None = None
    tool_calls_json: list[dict[str, Any]] | None = None
    created_at: datetime


class ChatHistoryResponse(BaseModel):
    session_uuid: UUID
    title: str
    created_at: datetime
    messages: list[ChatHistoryMessageResponse]


class AiMetricsResponse(BaseModel):
    total_runs: int
    avg_latency_ms: float
    total_tokens: int
    total_estimated_cost_usd: Decimal
    guardrail_overrides: int
    guardrail_blocks: int


__all__ = [
    "AiMetricsResponse",
    "CalculatedCostResultResponse",
    "CalculatedLineResponse",
    "ChatHistoryMessageResponse",
    "ChatHistoryResponse",
    "CalculationRunRequest",
    "CalculationRunResponse",
    "CopilotChatRequest",
    "CopilotChatResponse",
    "CopilotRunResult",
    "ExplainVarianceRequest",
    "KnowledgeSearchRequest",
    "KnowledgeSearchResponse",
    "KnowledgeSyncResponse",
    "MonthlyDigestRequest",
    "MonthlyDigestResponse",
    "RawMaterialShockRequest",
    "CostComponentOverrideRequest",
    "VarianceBreachScanResponse",
    "VarianceComparisonResponse",
    "VarianceDriverResponse",
    "WhatIfSimulationRequest",
    "WhatIfSimulationResponse",
    "WhatIfSimulationResultResponse",
]
