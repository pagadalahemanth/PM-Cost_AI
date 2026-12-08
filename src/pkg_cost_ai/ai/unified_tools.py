"""Seven allowlisted read-only costing tools for the unified copilot."""

import json
from dataclasses import asdict, is_dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session, sessionmaker

from pkg_cost_ai.ai.tools import VarianceToolSuite
from pkg_cost_ai.domain.exceptions import DomainError
from pkg_cost_ai.domain.what_if import (
    CostComponentOverride,
    RawMaterialPriceShock,
    WhatIfScenario,
)
from pkg_cost_ai.services.knowledge_service import KnowledgeService
from pkg_cost_ai.services.what_if_service import WhatIfService


class _ToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _PolicySearchArguments(_ToolArguments):
    query: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=3, ge=1, le=10)
    category: str | None = None


class _PriceShockArguments(_ToolArguments):
    material_code: str = Field(min_length=1, max_length=32)
    pct_change: Decimal | None = None
    new_unit_price: Decimal | None = None


class _ComponentOverrideArguments(_ToolArguments):
    component_code: str = Field(min_length=1, max_length=32)
    new_value: Decimal


class _WhatIfArguments(_ToolArguments):
    effective_on: date
    raw_material_shocks: list[_PriceShockArguments] = Field(
        default_factory=list,
        max_length=100,
    )
    component_overrides: list[_ComponentOverrideArguments] = Field(
        default_factory=list,
        max_length=100,
    )
    mapping_id: int | None = Field(default=None, gt=0)
    threshold_pct: Decimal = Decimal("5.00")
    scenario_name: str = Field(
        default="Copilot what-if scenario",
        min_length=1,
        max_length=120,
    )


def _json_default(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f"Value of type {type(value).__name__} is not JSON serializable.")


class UnifiedCopilotToolSuite:
    """Compose the five variance tools with policy search and what-if tools."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        knowledge_service: KnowledgeService,
        what_if_service: WhatIfService,
    ) -> None:
        self._variance_tools = VarianceToolSuite(session_factory)
        self._knowledge_service = knowledge_service
        self._what_if_service = what_if_service

    @staticmethod
    def get_tool_definitions() -> list[dict[str, Any]]:
        return [
            *VarianceToolSuite.get_tool_definitions(),
            {
                "type": "function",
                "function": {
                    "name": "search_costing_policies",
                    "description": (
                        "Search active synthetic formulas, governance rules, and "
                        "quotation procedures."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "minLength": 1},
                            "top_k": {
                                "type": "integer",
                                "minimum": 1,
                                "maximum": 10,
                                "default": 3,
                            },
                            "category": {
                                "type": ["string", "null"],
                                "enum": ["FORMULA", "GOVERNANCE", "SOP", None],
                            },
                        },
                        "required": ["query"],
                        "additionalProperties": False,
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "run_what_if_simulation",
                    "description": (
                        "Simulate deterministic material price shocks and "
                        "cost-component overrides without saving calculations."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "effective_on": {"type": "string", "format": "date"},
                            "raw_material_shocks": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "material_code": {"type": "string"},
                                        "pct_change": {
                                            "type": ["string", "number", "null"]
                                        },
                                        "new_unit_price": {
                                            "type": ["string", "number", "null"]
                                        },
                                    },
                                    "required": ["material_code"],
                                    "additionalProperties": False,
                                },
                            },
                            "component_overrides": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "component_code": {"type": "string"},
                                        "new_value": {
                                            "type": ["string", "number"]
                                        },
                                    },
                                    "required": ["component_code", "new_value"],
                                    "additionalProperties": False,
                                },
                            },
                            "mapping_id": {
                                "type": ["integer", "null"],
                                "minimum": 1,
                            },
                            "threshold_pct": {
                                "type": ["string", "number"],
                                "default": "5.00",
                            },
                            "scenario_name": {
                                "type": "string",
                                "default": "Copilot what-if scenario",
                            },
                        },
                        "required": ["effective_on"],
                        "additionalProperties": False,
                    },
                },
            },
        ]

    def execute(self, tool_name: str, arguments_json: str) -> str:
        """Validate and execute one read-only tool."""
        variance_tool_names = {
            "list_packaging_mappings",
            "compare_mapping_variance",
            "scan_threshold_breaches",
            "get_raw_material_price_history",
            "get_calculation_lineage",
        }
        if tool_name in variance_tool_names:
            return self._variance_tools.execute(tool_name, arguments_json)
        argument_models: dict[str, type[_ToolArguments]] = {
            "search_costing_policies": _PolicySearchArguments,
            "run_what_if_simulation": _WhatIfArguments,
        }
        argument_model = argument_models.get(tool_name)
        if argument_model is None:
            return json.dumps({"error": f"Tool {tool_name!r} is not allowlisted."})
        try:
            arguments = argument_model.model_validate_json(arguments_json)
            if isinstance(arguments, _PolicySearchArguments):
                result = self._knowledge_service.search(
                    query_text=arguments.query,
                    top_k=arguments.top_k,
                    category=arguments.category,
                )
            else:
                scenario = WhatIfScenario(
                    scenario_name=arguments.scenario_name,
                    raw_material_shocks=tuple(
                        RawMaterialPriceShock(
                            material_code=shock.material_code,
                            pct_change=shock.pct_change,
                            new_unit_price=shock.new_unit_price,
                        )
                        for shock in arguments.raw_material_shocks
                    ),
                    component_overrides=tuple(
                        CostComponentOverride(
                            component_code=override.component_code,
                            new_value=override.new_value,
                        )
                        for override in arguments.component_overrides
                    ),
                    threshold_pct=arguments.threshold_pct,
                )
                result = self._what_if_service.simulate(
                    effective_on=arguments.effective_on,
                    scenario=scenario,
                    mapping_id=arguments.mapping_id,
                )
            return json.dumps(result, default=_json_default, sort_keys=True)
        except (ValidationError, DomainError, ValueError, LookupError) as error:
            return json.dumps({"error": str(error)})
