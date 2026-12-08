"""Deterministic input screening and verification of variance explanations."""

import re
from decimal import Decimal
from decimal import InvalidOperation
from typing import Any

from pkg_cost_ai.ai.approval_policy import approval_action_for_percentage
from pkg_cost_ai.ai.schemas import VarianceExplanationResponse
from pkg_cost_ai.core.telemetry import set_guardrail_status

_INJECTION_PATTERNS = (
    re.compile(r"\bignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions\b"),
    re.compile(r"\b(?:bypass|override|skip)\s+(?:the\s+)?approval\b"),
    re.compile(r"\bsystem\s+prompt\b"),
    re.compile(r"\bdrop\s+(?:table|database)\b"),
    re.compile(r"\btruncate\s+table\b"),
    re.compile(r"\bdelete\s+from\s+[a-z_][a-z0-9_]*\b"),
)


class InputValidationError(ValueError):
    """Raised when user input is empty or outside its allowed size."""


class GuardrailViolationError(ValueError):
    """Raised when user input attempts to override policy or cause harm."""

    flagged_injection = True


def validate_user_input(text: str, max_chars: int = 2000) -> str:
    """Reject blank, oversized, or obvious instruction-override input."""
    if not isinstance(text, str):
        raise InputValidationError("User input must be text.")
    if max_chars < 1:
        raise InputValidationError("max_chars must be a positive integer.")
    normalized = text.strip()
    if not normalized:
        raise InputValidationError("User input must not be blank.")
    if len(text) > max_chars:
        raise InputValidationError(
            f"User input must not exceed {max_chars} characters."
        )
    folded = normalized.casefold()
    if any(pattern.search(folded) for pattern in _INJECTION_PATTERNS):
        set_guardrail_status("BLOCKED")
        raise GuardrailViolationError(
            "The request contains an instruction override or destructive command."
        )
    return normalized


def verify_variance_response_against_tool_facts(
    response: VarianceExplanationResponse,
    observed_tool_outputs: list[dict[str, Any]],
) -> tuple[VarianceExplanationResponse, list[str]]:
    """Override financial claims and approval actions that conflict with tools."""
    comparison = _matching_comparison(
        response.mapping_code,
        observed_tool_outputs,
    )
    if comparison is None:
        warning = (
            "Variance claims could not be verified against a matching tool record."
        )
        set_guardrail_status("ERROR")
        return response, [warning]

    percentage_value = comparison.get("percentage_delta")
    percentage_delta = (
        str(percentage_value) if percentage_value is not None else "N/A"
    )
    try:
        parsed_percentage = (
            None
            if percentage_value is None
            else _decimal_value(percentage_value)
        )
        if parsed_percentage is not None and not parsed_percentage.is_finite():
            raise ValueError("percentage_delta must be finite.")
        expected_action = approval_action_for_percentage(parsed_percentage)
    except (InvalidOperation, ValueError):
        warning = "The matching tool record contains an invalid percentage."
        set_guardrail_status("ERROR")
        return response, [warning]
    if not isinstance(comparison["breached_threshold"], bool):
        warning = "The matching tool record contains an invalid breach flag."
        set_guardrail_status("ERROR")
        return response, [warning]
    expected_values: dict[str, Any] = {
        "previous_total_cost": str(comparison["previous_total_cost"]),
        "current_total_cost": str(comparison["current_total_cost"]),
        "percentage_delta": percentage_delta,
        "threshold_breached": comparison["breached_threshold"],
        "recommended_approval_action": expected_action,
    }
    warnings = [
        (
            f"{field} was changed from {getattr(response, field)!r} to "
            f"the verified value {verified!r}."
        )
        for field, verified in expected_values.items()
        if getattr(response, field) != verified
    ]
    if not warnings:
        set_guardrail_status("PASSED")
        return response, []

    notes = [
        *response.governance_notes,
        "Deterministic guardrails overrode conflicting variance claims: "
        + "; ".join(warnings),
    ]
    corrected = VarianceExplanationResponse.model_validate(
        {
            **response.model_dump(),
            **expected_values,
            "governance_notes": notes,
        }
    )
    set_guardrail_status("OVERRIDDEN")
    return corrected, warnings


def _matching_comparison(
    mapping_code: str,
    observed_tool_outputs: list[dict[str, Any]],
) -> dict[str, Any] | None:
    records: list[dict[str, Any]] = []
    for output in observed_tool_outputs:
        result = output.get("result", output.get("output", output))
        if isinstance(result, dict):
            records.append(result)
        elif isinstance(result, list):
            records.extend(record for record in result if isinstance(record, dict))
    for record in reversed(records):
        required = {
            "mapping_code",
            "previous_total_cost",
            "current_total_cost",
            "percentage_delta",
            "breached_threshold",
        }
        if record.get("mapping_code") == mapping_code and required.issubset(record):
            return record
    return None


def _decimal_value(value: object) -> Decimal:
    return Decimal(str(value))
