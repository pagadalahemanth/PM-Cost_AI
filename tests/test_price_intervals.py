from datetime import date

import pytest

from pkg_cost_ai.domain.exceptions import PriceResolutionError
from pkg_cost_ai.domain.price_intervals import (
    EffectivePriceInterval,
    prior_intervals_to_close,
)


def test_prior_open_interval_can_close_at_new_half_open_start():
    existing = [
        EffectivePriceInterval(
            price_id=12,
            effective_from=date(2025, 1, 1),
            effective_to=None,
        )
    ]

    assert prior_intervals_to_close(
        date(2026, 4, 1),
        None,
        existing,
    ) == (12,)


def test_touching_half_open_intervals_do_not_overlap():
    existing = [
        EffectivePriceInterval(
            price_id=12,
            effective_from=date(2025, 1, 1),
            effective_to=date(2026, 4, 1),
        )
    ]

    assert prior_intervals_to_close(
        date(2026, 4, 1),
        None,
        existing,
    ) == ()


@pytest.mark.parametrize(
    "existing",
    [
        [
            EffectivePriceInterval(
                price_id=12,
                effective_from=date(2026, 2, 1),
                effective_to=date(2026, 6, 1),
            )
        ],
        [
            EffectivePriceInterval(
                price_id=12,
                effective_from=date(2025, 1, 1),
                effective_to=None,
            ),
            EffectivePriceInterval(
                price_id=13,
                effective_from=date(2025, 6, 1),
                effective_to=None,
            ),
        ],
    ],
)
def test_overlapping_non_prior_or_multiple_intervals_are_rejected(existing):
    with pytest.raises(PriceResolutionError, match="conflicts"):
        prior_intervals_to_close(
            date(2026, 4, 1),
            None,
            existing,
        )
