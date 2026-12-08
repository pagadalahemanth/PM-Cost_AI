"""Strictly read-only, allowlisted variance-analysis tools."""

import json
from contextlib import contextmanager
from dataclasses import asdict, is_dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Iterator

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from pkg_cost_ai.domain.exceptions import DomainError
from pkg_cost_ai.domain.variance import (
    VarianceComparisonResult,
    compare_calculations,
)
from pkg_cost_ai.repositories import CostingRepository


class _ToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _ListMappingsArguments(_ToolArguments):
    packaging_material_code: str | None = None


class _CompareVarianceArguments(_ToolArguments):
    mapping_id: int = Field(gt=0)
    baseline_date: date
    current_date: date
    threshold_pct: Decimal = Decimal("5.00")


class _ScanBreachesArguments(_ToolArguments):
    baseline_date: date
    current_date: date
    threshold_pct: Decimal = Decimal("5.00")


class _PriceHistoryArguments(_ToolArguments):
    material_code: str = Field(min_length=1, max_length=32)


class _CalculationLineageArguments(_ToolArguments):
    calculation_id: int = Field(gt=0)


def _json_default(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, (date, Decimal)):
        return value.isoformat() if isinstance(value, date) else str(value)
    raise TypeError(f"Value of type {type(value).__name__} is not JSON serializable.")


def _comparison_for_mapping(
    repository: CostingRepository,
    mapping_id: int,
    baseline_date: date,
    current_date: date,
    threshold_pct: Decimal,
) -> VarianceComparisonResult:
    baseline = repository.get_latest_calculation_for_mapping_date(
        mapping_id,
        baseline_date,
    )
    current = repository.get_latest_calculation_for_mapping_date(
        mapping_id,
        current_date,
    )
    if baseline is None:
        raise LookupError(
            f"No calculation found for mapping {mapping_id} on {baseline_date}."
        )
    if current is None:
        raise LookupError(
            f"No calculation found for mapping {mapping_id} on {current_date}."
        )
    return compare_calculations(baseline, current, threshold_pct)


class VarianceToolSuite:
    """Expose the five read-only queries available to the variance copilot."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    @contextmanager
    def _read_only_session(self) -> Iterator[Session]:
        with self._session_factory.begin() as session:
            if session.get_bind().dialect.name == "postgresql":
                session.execute(text("SET TRANSACTION READ ONLY"))
            yield session

    @staticmethod
    def get_tool_definitions() -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "list_packaging_mappings",
                    "description": "List active packaging cost mappings.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "packaging_material_code": {
                                "type": "string",
                                "description": "Optional finished packaging code.",
                            }
                        },
                        "additionalProperties": False,
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "compare_mapping_variance",
                    "description": (
                        "Compare saved cost calculations for one mapping on two dates."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "mapping_id": {"type": "integer"},
                            "baseline_date": {"type": "string", "format": "date"},
                            "current_date": {"type": "string", "format": "date"},
                            "threshold_pct": {
                                "type": "string",
                                "default": "5.00",
                            },
                        },
                        "required": [
                            "mapping_id",
                            "baseline_date",
                            "current_date",
                        ],
                        "additionalProperties": False,
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "scan_threshold_breaches",
                    "description": (
                        "Find mappings whose calculated cost changes exceed "
                        "a threshold."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "baseline_date": {"type": "string", "format": "date"},
                            "current_date": {"type": "string", "format": "date"},
                            "threshold_pct": {
                                "type": "string",
                                "default": "5.00",
                            },
                        },
                        "required": ["baseline_date", "current_date"],
                        "additionalProperties": False,
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_raw_material_price_history",
                    "description": (
                        "Retrieve effective-dated supplier prices for a material."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "material_code": {"type": "string", "minLength": 1}
                        },
                        "required": ["material_code"],
                        "additionalProperties": False,
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_calculation_lineage",
                    "description": (
                        "Retrieve one saved calculation and its immutable input and "
                        "line snapshots."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "calculation_id": {"type": "integer"}
                        },
                        "required": ["calculation_id"],
                        "additionalProperties": False,
                    },
                },
            },
        ]

    def execute(self, tool_name: str, arguments_json: str) -> str:
        """Validate and run one allowlisted read-only query."""
        argument_models: dict[str, type[_ToolArguments]] = {
            "list_packaging_mappings": _ListMappingsArguments,
            "compare_mapping_variance": _CompareVarianceArguments,
            "scan_threshold_breaches": _ScanBreachesArguments,
            "get_raw_material_price_history": _PriceHistoryArguments,
            "get_calculation_lineage": _CalculationLineageArguments,
        }
        argument_model = argument_models.get(tool_name)
        if argument_model is None:
            return json.dumps({"error": f"Tool {tool_name!r} is not allowlisted."})

        try:
            arguments = argument_model.model_validate_json(arguments_json)
            with self._read_only_session() as session:
                repository = CostingRepository(session)
                if isinstance(arguments, _ListMappingsArguments):
                    result = repository.list_mappings_summary(
                        arguments.packaging_material_code
                    )
                elif isinstance(arguments, _CompareVarianceArguments):
                    result = _comparison_for_mapping(
                        repository,
                        arguments.mapping_id,
                        arguments.baseline_date,
                        arguments.current_date,
                        arguments.threshold_pct,
                    )
                elif isinstance(arguments, _ScanBreachesArguments):
                    mapping_ids = repository.list_active_mapping_ids_for_both_dates(
                        arguments.baseline_date,
                        arguments.current_date,
                    )
                    result = []
                    for mapping_id in mapping_ids:
                        comparison = _comparison_for_mapping(
                            repository,
                            mapping_id,
                            arguments.baseline_date,
                            arguments.current_date,
                            arguments.threshold_pct,
                        )
                        if comparison.breached_threshold:
                            result.append(comparison)
                elif isinstance(arguments, _PriceHistoryArguments):
                    result = repository.get_raw_material_price_history(
                        arguments.material_code
                    )
                else:
                    result = repository.get_calculation_record(
                        arguments.calculation_id
                    )
                    if result is None:
                        raise LookupError(
                            "Calculation "
                            f"{arguments.calculation_id} was not found."
                        )
            return json.dumps(result, default=_json_default, sort_keys=True)
        except (ValidationError, DomainError, ValueError, LookupError) as error:
            return json.dumps({"error": str(error)})
