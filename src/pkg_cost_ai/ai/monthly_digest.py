"""Structured executive summaries grounded in deterministic variance scans."""

import json
from datetime import date
from decimal import Decimal

from pydantic import ValidationError

from pkg_cost_ai.ai.approval_policy import approval_action_for_percentage
from pkg_cost_ai.ai.llm_client import LLMClient
from pkg_cost_ai.ai.schemas import MonthlyDigestItem, MonthlyDigestResponse
from pkg_cost_ai.ai.ingestion import AIResponseError
from pkg_cost_ai.domain.exceptions import DomainError
from pkg_cost_ai.domain.variance import VarianceComparisonResult
from pkg_cost_ai.services.knowledge_service import KnowledgeService
from pkg_cost_ai.services.variance_service import VarianceService

_RESPONSE_SCHEMA = MonthlyDigestResponse.model_json_schema()
_SYSTEM_PROMPT = """\
You are preparing a synthetic monthly Finance and Procurement digest.
Use only the supplied variance records and retrieved governance text. Do not
recalculate values, add mappings, or invent dates, drivers, or approval actions.
Return a JSON object matching the supplied MonthlyDigestResponse schema.
"""


class MonthlyDigestGenerator:
    """Scan saved calculation breaches, then synthesize a bounded brief."""

    def __init__(
        self,
        llm_client: LLMClient,
        variance_service: VarianceService,
        knowledge_service: KnowledgeService | None = None,
    ) -> None:
        self._llm_client = llm_client
        self._variance_service = variance_service
        self._knowledge_service = knowledge_service

    def generate(
        self,
        baseline_date: date,
        current_date: date,
        threshold_pct: Decimal = Decimal("5.00"),
    ) -> MonthlyDigestResponse:
        if current_date <= baseline_date:
            raise DomainError("current_date must be later than baseline_date.")
        if not threshold_pct.is_finite() or threshold_pct < 0:
            raise DomainError("The variance threshold must be finite and non-negative.")

        comparisons = self._variance_service.scan_threshold_breaches(
            baseline_date,
            current_date,
            threshold_pct,
        )
        facts = [_comparison_facts(comparison) for comparison in comparisons]
        policies = (
            self._knowledge_service.search(
                "variance thresholds approval matrix finance procurement governance",
                top_k=3,
                category="GOVERNANCE",
            )
            if self._knowledge_service is not None
            else []
        )
        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    "Create a concise executive summary, negotiation points, and "
                    "governance reminders from these verified records. Preserve "
                    "the exact values and return all required JSON fields.\n"
                    f"Schema: {json.dumps(_RESPONSE_SCHEMA, separators=(',', ':'))}\n"
                    f"Baseline date: {baseline_date.isoformat()}\n"
                    f"Current date: {current_date.isoformat()}\n"
                    f"Threshold: {threshold_pct}\n"
                    f"Breaches: {json.dumps(facts, sort_keys=True)}\n"
                    f"Governance evidence: {json.dumps(policies, sort_keys=True)}"
                ),
            },
        ]
        drafted = self._complete_with_repair(messages)

        return MonthlyDigestResponse(
            baseline_date=baseline_date.isoformat(),
            current_date=current_date.isoformat(),
            threshold_pct=str(threshold_pct),
            executive_summary=drafted.executive_summary,
            breached_count=len(comparisons),
            top_breaches=[
                _digest_item(comparison)
                for comparison in comparisons[:5]
            ],
            negotiation_talking_points=drafted.negotiation_talking_points,
            governance_reminders=drafted.governance_reminders,
        )

    def _complete_with_repair(
        self,
        messages: list[dict[str, str]],
    ) -> MonthlyDigestResponse:
        response = self._llm_client.complete(
            messages=messages,
            response_schema=_RESPONSE_SCHEMA,
        )
        if response.tool_calls:
            raise AIResponseError(
                "The monthly digest generator unexpectedly requested a tool."
            )
        try:
            return MonthlyDigestResponse.model_validate_json(
                response.content or ""
            )
        except ValidationError as first_error:
            repair_messages = [
                *messages,
                {"role": "assistant", "content": response.content or ""},
                {
                    "role": "user",
                    "content": (
                        "Repair the JSON response to match the supplied schema. "
                        "Do not add unsupported facts. Validation errors: "
                        f"{first_error}"
                    ),
                },
            ]
        repaired = self._llm_client.complete(
            messages=repair_messages,
            response_schema=_RESPONSE_SCHEMA,
        )
        if repaired.tool_calls:
            raise AIResponseError(
                "The monthly digest generator requested a tool during repair."
            )
        try:
            return MonthlyDigestResponse.model_validate_json(
                repaired.content or ""
            )
        except ValidationError as error:
            raise AIResponseError(
                "The monthly digest generator did not return valid structured "
                "data after one repair attempt."
            ) from error


def _comparison_facts(
    comparison: VarianceComparisonResult,
) -> dict[str, object]:
    percentage_delta = (
        str(comparison.percentage_delta)
        if comparison.percentage_delta is not None
        else "N/A"
    )
    primary_driver = (
        f"{comparison.drivers[0].component_type}:"
        f"{comparison.drivers[0].label}"
        if comparison.drivers
        else "No line-level driver available"
    )
    return {
        "mapping_code": comparison.mapping_code,
        "packaging_material_code": comparison.packaging_material_code,
        "previous_total_cost": str(comparison.previous_total_cost),
        "current_total_cost": str(comparison.current_total_cost),
        "percentage_delta": percentage_delta,
        "approval_action": approval_action_for_percentage(
            comparison.percentage_delta
        ),
        "primary_driver": primary_driver,
    }


def _digest_item(comparison: VarianceComparisonResult) -> MonthlyDigestItem:
    facts = _comparison_facts(comparison)
    return MonthlyDigestItem.model_validate(facts)
