"""Deterministic scoring and review policy for catalog entity matches."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import TypeAlias

from pkg_cost_ai.domain.exceptions import DomainError

ZERO = Decimal("0")
ONE = Decimal("1")
VECTOR_WEIGHT = Decimal("0.65")
LEXICAL_WEIGHT = Decimal("0.35")
EXACT_CODE_BOOST = Decimal("0.20")
AUTO_MATCH_THRESHOLD = Decimal("0.85")
MIN_CONFIDENCE_MARGIN = Decimal("0.05")
SCORE_QUANTUM = Decimal("0.0001")


@dataclass(frozen=True)
class MatchCandidate:
    entity_type: str
    entity_id: int
    entity_code: str
    canonical_text: str
    vector_score: Decimal
    lexical_score: Decimal
    exact_code_match: bool
    exact_code_boost: Decimal
    combined_score: Decimal


MatchEvaluation: TypeAlias = tuple[MatchCandidate | None, Decimal, bool]


def _normalized_score(value: Decimal | float | int) -> Decimal:
    score = Decimal(str(value))
    if not score.is_finite():
        raise DomainError("Entity match scores must be finite numbers.")
    return min(ONE, max(ZERO, score))


def compute_hybrid_score(
    vector_score: Decimal | float | int,
    lexical_score: Decimal | float | int,
    exact_code_match: bool = False,
) -> Decimal:
    """Combine normalized vector and lexical scores with an exact-code boost."""
    vector = _normalized_score(vector_score)
    lexical = _normalized_score(lexical_score)
    score = VECTOR_WEIGHT * vector + LEXICAL_WEIGHT * lexical
    if exact_code_match:
        score += EXACT_CODE_BOOST
    return min(ONE, score).quantize(SCORE_QUANTUM, rounding=ROUND_HALF_UP)


def evaluate_match_confidence(
    candidates: list[MatchCandidate] | tuple[MatchCandidate, ...],
    auto_threshold: Decimal = AUTO_MATCH_THRESHOLD,
    min_margin: Decimal = MIN_CONFIDENCE_MARGIN,
) -> MatchEvaluation:
    """Select the best match and auto-accept only a confident, distinct winner."""
    if not ZERO <= auto_threshold <= ONE:
        raise DomainError("The auto-match threshold must be between zero and one.")
    if not ZERO <= min_margin <= ONE:
        raise DomainError("The confidence margin must be between zero and one.")
    if not candidates:
        return None, ZERO.quantize(SCORE_QUANTUM), False

    ordered = sorted(
        candidates,
        key=lambda candidate: (
            -candidate.combined_score,
            candidate.entity_code.casefold(),
            candidate.entity_id,
        ),
    )
    best = ordered[0]
    margin = (
        best.combined_score - ordered[1].combined_score
        if len(ordered) > 1
        else best.combined_score
    )
    confidence = _normalized_score(best.combined_score).quantize(
        SCORE_QUANTUM,
        rounding=ROUND_HALF_UP,
    )
    is_auto_matched = (
        confidence >= auto_threshold
        and margin >= min_margin
    )
    return best, confidence, is_auto_matched


def determine_item_routing(
    raw_material_result: MatchEvaluation,
    supplier_result: MatchEvaluation,
    site_result_or_none: MatchEvaluation | None,
) -> tuple[str, Decimal]:
    """Require every requested entity to pass policy before automatic routing."""
    results = [raw_material_result, supplier_result]
    if site_result_or_none is not None:
        results.append(site_result_or_none)

    confidence = min(result[1] for result in results)
    fully_matched = all(
        candidate is not None and is_auto_matched
        for candidate, _, is_auto_matched in results
    )
    status = "AUTO_MATCHED" if fully_matched else "NEEDS_REVIEW"
    return status, confidence
