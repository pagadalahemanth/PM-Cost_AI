from decimal import Decimal

import pytest

from pkg_cost_ai.domain.entity_resolution import (
    MatchCandidate,
    compute_hybrid_score,
    determine_item_routing,
    evaluate_match_confidence,
)
from pkg_cost_ai.domain.exceptions import DomainError


def candidate(
    entity_id: int,
    entity_code: str,
    score: str,
) -> MatchCandidate:
    return MatchCandidate(
        entity_type="RAW_MATERIAL",
        entity_id=entity_id,
        entity_code=entity_code,
        canonical_text=f"{entity_code} synthetic",
        vector_score=Decimal(score),
        lexical_score=Decimal(score),
        exact_code_match=False,
        exact_code_boost=Decimal("0"),
        combined_score=Decimal(score),
    )


def test_hybrid_score_uses_weights_and_caps_exact_code_boost():
    assert compute_hybrid_score("0.8", "0.6") == Decimal("0.7300")
    assert (
        compute_hybrid_score("0.8", "0.6", exact_code_match=True)
        == Decimal("0.9300")
    )
    assert (
        compute_hybrid_score("1", "1", exact_code_match=True)
        == Decimal("1.0000")
    )


def test_match_requires_threshold_and_minimum_margin():
    best, confidence, automatic = evaluate_match_confidence(
        [candidate(1, "RM-SYN-001", "0.9400"), candidate(2, "RM-SYN-002", "0.9000")]
    )

    assert best is not None and best.entity_id == 1
    assert confidence == Decimal("0.9400")
    assert automatic is False

    _, _, automatic = evaluate_match_confidence(
        [candidate(1, "RM-SYN-001", "0.9500"), candidate(2, "RM-SYN-002", "0.8000")]
    )
    assert automatic is True


def test_empty_candidates_and_invalid_thresholds_route_to_review():
    assert evaluate_match_confidence([]) == (None, Decimal("0.0000"), False)
    with pytest.raises(DomainError, match="threshold"):
        evaluate_match_confidence([], auto_threshold=Decimal("1.1"))


def test_item_routing_requires_site_match_only_when_a_site_was_extracted():
    raw_result = (candidate(1, "RM-SYN-001", "0.9500"), Decimal("0.9500"), True)
    supplier_result = (
        candidate(2, "SUP-SYN-001", "0.9000"),
        Decimal("0.9000"),
        True,
    )
    site_result = (candidate(3, "SITE-SYN-001", "0.4000"), Decimal("0.4000"), False)

    assert determine_item_routing(raw_result, supplier_result, None) == (
        "AUTO_MATCHED",
        Decimal("0.9000"),
    )
    assert determine_item_routing(raw_result, supplier_result, site_result) == (
        "NEEDS_REVIEW",
        Decimal("0.4000"),
    )
