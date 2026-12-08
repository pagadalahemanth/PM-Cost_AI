"""Deterministic scoring functions shared by tests and the evaluation runner."""

from collections.abc import Sequence


def check_numeric_faithfulness(
    cited_numbers: list[str],
    allowed_ground_truth_numbers: set[str],
) -> tuple[bool, list[str]]:
    """Return whether every cited numeric string has an allowed source."""
    fabricated: list[str] = []
    seen: set[str] = set()
    for number in cited_numbers:
        normalized = number.strip()
        if normalized and normalized not in allowed_ground_truth_numbers:
            if normalized not in seen:
                fabricated.append(normalized)
                seen.add(normalized)
    return not fabricated, fabricated


def compute_precision_at_1_and_recall_at_k(
    predictions: list[list[str]],
    expected: list[str],
    k: int = 3,
) -> dict[str, float]:
    """Compute top-1 precision and expected-entity recall across cases."""
    if k < 1:
        raise ValueError("k must be at least one.")
    if len(predictions) != len(expected):
        raise ValueError("predictions and expected must have equal lengths.")
    if not expected:
        return {"precision_at_1": 0.0, "recall_at_k": 0.0}

    top_one_hits = 0
    recall_hits = 0
    for ranking, expected_code in zip(predictions, expected):
        if ranking and ranking[0] == expected_code:
            top_one_hits += 1
        if expected_code in ranking[:k]:
            recall_hits += 1
    total = len(expected)
    return {
        "precision_at_1": top_one_hits / total,
        "recall_at_k": recall_hits / total,
    }


def compute_tool_recall(
    actual_tools: Sequence[str],
    expected_tools: Sequence[str],
) -> float:
    """Measure the fraction of expected tool types observed at least once."""
    expected = set(expected_tools)
    if not expected:
        return 1.0
    return len(expected.intersection(actual_tools)) / len(expected)
