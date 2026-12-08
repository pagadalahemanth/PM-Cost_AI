"""Application workflows for deterministic cost calculations."""

from datetime import date

from sqlalchemy.orm import Session, sessionmaker

from pkg_cost_ai.domain.cost_calculator import calculate_packaging_cost
from pkg_cost_ai.repositories import CostingRepository


class CostingService:
    """Coordinates input loading, domain calculation, and persistence."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def run_calculation_for_mapping(
        self,
        mapping_id: int,
        effective_on: date,
    ) -> int:
        """Calculate and persist one mapping's cost in a transaction."""
        with self._session_factory.begin() as session:
            repository = CostingRepository(session)
            request = repository.get_mapping_bundle(mapping_id, effective_on)
            result = calculate_packaging_cost(request)
            calculation = repository.save_calculation(result)
            return calculation.id

    def run_all_active_calculations(self, effective_on: date) -> list[int]:
        """Calculate each mapping active on the requested business date."""
        with self._session_factory.begin() as session:
            mapping_ids = CostingRepository(session).list_active_mappings_for_date(
                effective_on
            )
        return [
            self.run_calculation_for_mapping(mapping_id, effective_on)
            for mapping_id in mapping_ids
        ]
