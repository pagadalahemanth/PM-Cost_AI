"""Pure rules for non-overlapping effective-dated material prices."""

from dataclasses import dataclass
from datetime import date

from pkg_cost_ai.domain.exceptions import PriceResolutionError


@dataclass(frozen=True)
class EffectivePriceInterval:
    price_id: int
    effective_from: date
    effective_to: date | None


def prior_intervals_to_close(
    incoming_from: date,
    incoming_to: date | None,
    existing_intervals: list[EffectivePriceInterval],
) -> tuple[int, ...]:
    """Return one eligible prior open interval to close, or reject conflicts."""
    overlaps = [
        interval
        for interval in existing_intervals
        if (incoming_to is None or interval.effective_from < incoming_to)
        and (
            interval.effective_to is None
            or incoming_from < interval.effective_to
        )
    ]
    if not overlaps:
        return ()

    closable = [
        interval
        for interval in overlaps
        if interval.effective_to is None
        and interval.effective_from < incoming_from
    ]
    if len(overlaps) == 1 and len(closable) == 1:
        return (closable[0].price_id,)
    raise PriceResolutionError(
        "The quote price interval conflicts with an existing price interval."
    )
