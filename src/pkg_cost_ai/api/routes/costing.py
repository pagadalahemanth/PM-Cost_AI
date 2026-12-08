"""Calculation and variance routes."""

from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, sessionmaker

from pkg_cost_ai.api.dependencies import (
    get_costing_service,
    get_session_factory,
    get_variance_service,
)
from pkg_cost_ai.api.schemas import (
    CalculationRunRequest,
    CalculationRunResponse,
    VarianceBreachScanResponse,
    VarianceComparisonResponse,
)
from pkg_cost_ai.domain.exceptions import DomainError, InvalidMappingError
from pkg_cost_ai.infrastructure.database.models import CostCalculation
from pkg_cost_ai.services import CostingService, VarianceService

router = APIRouter(prefix="/api/v1")


@router.post(
    "/calculations/run",
    response_model=CalculationRunResponse,
)
def run_calculation(
    request: CalculationRunRequest,
    costing_service: Annotated[CostingService, Depends(get_costing_service)],
    session_factory: Annotated[
        sessionmaker[Session],
        Depends(get_session_factory),
    ],
) -> CalculationRunResponse:
    try:
        calculation_id = costing_service.run_calculation_for_mapping(
            request.mapping_id,
            request.effective_on,
        )
    except InvalidMappingError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except DomainError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    with session_factory.begin() as session:
        calculation = session.get(CostCalculation, calculation_id)
        if calculation is None:
            raise HTTPException(
                status_code=500,
                detail="Saved calculation could not be reloaded.",
            )
        return CalculationRunResponse(
            calculation_id=calculation.id,
            total_cost=str(calculation.total_cost),
        )


@router.get(
    "/variances/compare",
    response_model=VarianceComparisonResponse,
)
def compare_variance(
    mapping_id: Annotated[int, Query(gt=0)],
    baseline_date: date,
    current_date: date,
    threshold_pct: Annotated[Decimal, Query(ge=0)] = Decimal("5.00"),
    variance_service: VarianceService = Depends(get_variance_service),
) -> VarianceComparisonResponse:
    try:
        result = variance_service.compare_for_mapping(
            mapping_id,
            baseline_date,
            current_date,
            threshold_pct,
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except DomainError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return VarianceComparisonResponse.model_validate(result)


@router.get(
    "/variances/breaches",
    response_model=VarianceBreachScanResponse,
)
def scan_variance_breaches(
    baseline_date: date,
    current_date: date,
    threshold_pct: Annotated[Decimal, Query(ge=0)] = Decimal("5.00"),
    variance_service: VarianceService = Depends(get_variance_service),
) -> VarianceBreachScanResponse:
    comparisons = variance_service.scan_threshold_breaches(
        baseline_date,
        current_date,
        threshold_pct,
    )
    return VarianceBreachScanResponse(
        comparisons=[
            VarianceComparisonResponse.model_validate(result)
            for result in comparisons
        ]
    )
