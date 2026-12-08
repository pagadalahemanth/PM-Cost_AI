"""Shared deterministic approval-band mapping for variance percentages."""

from decimal import Decimal


def approval_action_for_percentage(
    percentage_delta: Decimal | None,
) -> str:
    if percentage_delta is None:
        return "AUTO_APPROVE_ELIGIBLE"
    percentage = abs(percentage_delta)
    if percentage <= Decimal("5.00"):
        return "AUTO_APPROVE_ELIGIBLE"
    if percentage <= Decimal("10.00"):
        return "L1_L2_REVIEW_REQUIRED"
    return "FINANCE_ESCALATION"
