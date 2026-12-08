"""Read-only application workflow for what-if cost simulations."""

from datetime import date

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from pkg_cost_ai.domain.cost_calculator import CostCalculationRequest
from pkg_cost_ai.domain.what_if import (
    WhatIfScenario,
    WhatIfSimulationResult,
    simulate_packaging_cost,
)
from pkg_cost_ai.repositories import CostingRepository


class WhatIfService:
    """Load costing inputs and simulate scenarios without persisting results."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def simulate(
        self,
        effective_on: date,
        scenario: WhatIfScenario,
        mapping_id: int | None = None,
    ) -> list[WhatIfSimulationResult]:
        with self._session_factory.begin() as session:
            if session.get_bind().dialect.name == "postgresql":
                session.execute(text("SET TRANSACTION READ ONLY"))
            repository = CostingRepository(session)
            mapping_ids = (
                [mapping_id]
                if mapping_id is not None
                else repository.list_active_mapping_ids_for_both_dates(
                    effective_on,
                    effective_on,
                )
            )
            requests: list[CostCalculationRequest] = [
                repository.get_mapping_bundle(identifier, effective_on)
                for identifier in mapping_ids
            ]

        return [
            simulate_packaging_cost(request, scenario)
            for request in requests
        ]
