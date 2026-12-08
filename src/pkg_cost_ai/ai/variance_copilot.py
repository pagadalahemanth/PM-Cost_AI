"""Tool-calling assistant for evidence-grounded cost explanations."""

import json
from datetime import date
from decimal import Decimal
from time import perf_counter
from typing import Any

from pydantic import ValidationError

from pkg_cost_ai.ai.approval_policy import approval_action_for_percentage
from pkg_cost_ai.ai.guardrails import (
    validate_user_input,
    verify_variance_response_against_tool_facts,
)
from pkg_cost_ai.ai.llm_client import LLMClient, ToolCallRequest
from pkg_cost_ai.ai.schemas import (
    CopilotRunResult,
    VarianceDriverCitation,
    VarianceExplanationResponse,
)
from pkg_cost_ai.ai.tools import VarianceToolSuite
from pkg_cost_ai.core.telemetry import record_tool_calls

SYSTEM_PROMPT = """\
You are a packaging material cost variance analyst.
You MUST inspect verified database facts using the provided tools before answering.
NEVER invent or calculate numbers mentally; quote exact decimal strings returned
by tools. Do not claim facts that are not supported by tool results.
Approval action policy: if abs(percentage_delta) <= 5.00, use
AUTO_APPROVE_ELIGIBLE; if 5.00 < abs(percentage_delta) <= 10.00, use
L1_L2_REVIEW_REQUIRED; if > 10.00, use FINANCE_ESCALATION.
Your final answer MUST be a JSON object conforming to the requested schema.
"""

_RESPONSE_SCHEMA = VarianceExplanationResponse.model_json_schema()


def _source_for_driver(
    evidence: dict[str, Any],
    baseline_calculation_id: int,
    current_calculation_id: int,
) -> str:
    sources = []
    for label, key in (
        ("raw_material_price", "price_id"),
        ("recipe_component", "recipe_component_id"),
        ("cost_structure_component", "cost_structure_component_id"),
    ):
        previous_id = evidence.get(f"previous_{key}")
        current_id = evidence.get(f"current_{key}")
        if previous_id is not None or current_id is not None:
            sources.append(
                f"{label}#{previous_id if previous_id is not None else 'absent'}"
                f" -> {label}#{current_id if current_id is not None else 'absent'}"
            )
    if sources:
        return "; ".join(sources)
    return (
        f"cost_calculation#{baseline_calculation_id}"
        f" -> cost_calculation#{current_calculation_id}"
    )


def _approval_action(percentage_delta: str) -> str:
    percentage = (
        None if percentage_delta == "N/A" else Decimal(percentage_delta)
    )
    return approval_action_for_percentage(percentage)


def _verified_comparison(
    tool_results: list[tuple[str, Any]],
) -> dict[str, Any] | None:
    for tool_name, result in reversed(tool_results):
        if tool_name == "compare_mapping_variance" and isinstance(result, dict):
            if "baseline_calculation_id" in result and "drivers" in result:
                return result
        if tool_name == "scan_threshold_breaches" and isinstance(result, list):
            for comparison in result:
                if (
                    isinstance(comparison, dict)
                    and "baseline_calculation_id" in comparison
                ):
                    return comparison
    return None


def _ground_explanation(
    explanation: VarianceExplanationResponse,
    comparison: dict[str, Any] | None,
    tool_calls_made: list[str],
) -> VarianceExplanationResponse:
    if comparison is None:
        return VarianceExplanationResponse(
            **{
                **explanation.model_dump(),
                "tool_calls_made": tool_calls_made,
            }
        )

    baseline_calculation_id = comparison["baseline_calculation_id"]
    current_calculation_id = comparison["current_calculation_id"]
    citations = [
        VarianceDriverCitation(
            driver_label=driver["label"],
            component_type=driver["component_type"],
            previous_amount=str(driver["previous_amount"]),
            current_amount=str(driver["current_amount"]),
            delta_amount=str(driver["amount_delta"]),
            price_effect=(
                str(driver["price_effect"])
                if driver.get("price_effect") is not None
                else None
            ),
            quantity_effect=(
                str(driver["quantity_effect"])
                if driver.get("quantity_effect") is not None
                else None
            ),
            evidence_source=_source_for_driver(
                driver.get("evidence", {}),
                baseline_calculation_id,
                current_calculation_id,
            ),
        )
        for driver in comparison["drivers"]
    ]
    percentage_delta = (
        str(comparison["percentage_delta"])
        if comparison["percentage_delta"] is not None
        else "N/A"
    )
    return VarianceExplanationResponse(
        summary=explanation.summary,
        mapping_code=comparison["mapping_code"],
        packaging_material_code=comparison["packaging_material_code"],
        baseline_date=comparison["baseline_date"],
        current_date=comparison["current_date"],
        previous_total_cost=str(comparison["previous_total_cost"]),
        current_total_cost=str(comparison["current_total_cost"]),
        absolute_delta=str(comparison["absolute_delta"]),
        percentage_delta=percentage_delta,
        threshold_breached=comparison["breached_threshold"],
        recommended_approval_action=_approval_action(percentage_delta),
        key_drivers=citations,
        governance_notes=explanation.governance_notes,
        tool_calls_made=tool_calls_made,
        data_gaps=explanation.data_gaps,
    )


class VarianceCopilot:
    """Runs a bounded tool-calling loop and validates its structured response."""

    def __init__(
        self,
        llm_client: LLMClient,
        tool_suite: VarianceToolSuite,
        max_iterations: int = 6,
    ) -> None:
        if max_iterations < 1:
            raise ValueError("max_iterations must be at least one.")
        self._llm_client = llm_client
        self._tool_suite = tool_suite
        self._max_iterations = max_iterations

    def explain(
        self,
        question: str,
        baseline_date: date | None = None,
        current_date: date | None = None,
    ) -> CopilotRunResult:
        """Use verified database tools before producing a structured explanation."""
        question = validate_user_input(question)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Question: {question}\n"
                    f"Baseline date: {baseline_date or 'not supplied'}\n"
                    f"Current date: {current_date or 'not supplied'}\n"
                    "Use read-only tools to find the relevant mapping and compare "
                    "saved calculations before explaining the variance."
                ),
            },
        ]
        tool_calls_made: list[str] = []
        tool_results: list[tuple[str, Any]] = []
        prompt_tokens = 0
        completion_tokens = 0
        final_requested = False
        correction_used = False
        started_at = perf_counter()

        for iteration in range(1, self._max_iterations + 1):
            response = self._llm_client.complete(
                messages=messages,
                tools=(
                    None
                    if final_requested
                    else self._tool_suite.get_tool_definitions()
                ),
                response_schema=_RESPONSE_SCHEMA if final_requested else None,
            )
            prompt_tokens += response.prompt_tokens
            completion_tokens += response.completion_tokens

            if response.tool_calls:
                if final_requested:
                    raise RuntimeError(
                        "The LLM requested tools during structured final synthesis."
                    )
                record_tool_calls(len(response.tool_calls))
                messages.append(
                    {
                        "role": "assistant",
                        "content": response.content,
                        "tool_calls": [
                            {
                                "id": tool_call.id,
                                "type": "function",
                                "function": {
                                    "name": tool_call.name,
                                    "arguments": tool_call.arguments_json,
                                },
                            }
                            for tool_call in response.tool_calls
                        ],
                    }
                )
                for tool_call in response.tool_calls:
                    tool_calls_made.append(tool_call.name)
                    tool_output = self._tool_suite.execute(
                        tool_call.name,
                        tool_call.arguments_json,
                    )
                    try:
                        parsed_output = json.loads(tool_output)
                    except json.JSONDecodeError:
                        parsed_output = {"error": "Tool returned invalid JSON."}
                    tool_results.append((tool_call.name, parsed_output))
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": tool_output,
                        }
                    )
                continue

            if final_requested:
                try:
                    explanation = VarianceExplanationResponse.model_validate_json(
                        response.content or ""
                    )
                except ValidationError as error:
                    if correction_used:
                        raise RuntimeError(
                            "The LLM did not return valid variance explanation JSON "
                            "after one correction attempt."
                        ) from error
                    correction_used = True
                    messages.extend(
                        [
                            {
                                "role": "assistant",
                                "content": response.content or "",
                            },
                            {
                                "role": "user",
                                "content": (
                                    "Correct the previous response. Return only one "
                                    "valid JSON object matching the supplied schema. "
                                    "Use only facts from the tool results."
                                ),
                            },
                        ]
                    )
                    continue
                if not tool_calls_made:
                    raise RuntimeError(
                        "The LLM returned a final answer without inspecting a tool."
                    )
                comparison = _verified_comparison(tool_results)
                if comparison is None:
                    raise RuntimeError(
                        "No verified variance comparison was returned by the tools."
                    )
                explanation = _ground_explanation(
                    explanation,
                    comparison,
                    tool_calls_made,
                )
                explanation, guardrail_warnings = (
                    verify_variance_response_against_tool_facts(
                        explanation,
                        [
                            {"name": name, "result": result}
                            for name, result in tool_results
                        ],
                    )
                )
                return CopilotRunResult(
                    explanation=explanation,
                    iterations=iteration,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    latency_ms=(perf_counter() - started_at) * 1000,
                    guardrail_warnings=guardrail_warnings,
                )

            if not tool_calls_made:
                messages.extend(
                    [
                        {
                            "role": "assistant",
                            "content": response.content or "",
                        },
                        {
                            "role": "user",
                            "content": (
                                "Before answering, call at least one relevant "
                                "read-only database tool and use its verified result."
                            ),
                        },
                    ]
                )
                continue

            messages.extend(
                [
                    {
                        "role": "assistant",
                        "content": response.content or "",
                    },
                    {
                        "role": "user",
                        "content": (
                            "Now produce the final JSON response using only verified "
                            "tool results. Do not call more tools in this synthesis."
                        ),
                    },
                ]
            )
            final_requested = True

        raise RuntimeError(
            f"Variance copilot exceeded max_iterations={self._max_iterations} "
            f"after {len(tool_calls_made)} tool calls."
        )
