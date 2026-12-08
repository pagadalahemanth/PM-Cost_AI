"""Application workflows for deterministic variance comparisons."""

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session, sessionmaker

from pkg_cost_ai.domain.variance import (
    VarianceComparisonResult,
    compare_calculations,
)
from pkg_cost_ai.repositories import CostingRepository


class VarianceService:
    """Compares persisted calculations without changing their history."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def compare_for_mapping(
        self,
        mapping_id: int,
        baseline_date: date,
        current_date: date,
        threshold_pct: Decimal = Decimal("5.00"),
    ) -> VarianceComparisonResult:
        """Compare the latest saved calculation on each requested date."""
        with self._session_factory.begin() as session:
            repository = CostingRepository(session)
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
                    f"No calculation found for mapping {mapping_id} "
                    f"on {baseline_date}."
                )
            if current is None:
                raise LookupError(
                    f"No calculation found for mapping {mapping_id} "
                    f"on {current_date}."
                )
            return compare_calculations(baseline, current, threshold_pct)

    def scan_threshold_breaches(
        self,
        baseline_date: date,
        current_date: date,
        threshold_pct: Decimal = Decimal("5.00"),
    ) -> list[VarianceComparisonResult]:
        """Return comparisons that exceed the requested variance threshold."""
        comparisons: list[VarianceComparisonResult] = []
        with self._session_factory.begin() as session:
            repository = CostingRepository(session)
            mapping_ids = repository.list_active_mapping_ids_for_both_dates(
                baseline_date,
                current_date,
            )
            for mapping_id in mapping_ids:
                baseline = repository.get_latest_calculation_for_mapping_date(
                    mapping_id,
                    baseline_date,
                )
                current = repository.get_latest_calculation_for_mapping_date(
                    mapping_id,
                    current_date,
                )
                if baseline is None or current is None:
                    continue
                comparison = compare_calculations(
                    baseline,
                    current,
                    threshold_pct,
                )
                if comparison.breached_threshold:
                    comparisons.append(comparison)
        comparisons.sort(
            key=lambda result: (
                -abs(result.percentage_delta or Decimal("0")),
                result.mapping_id,
            ),
        )
        return comparisons
