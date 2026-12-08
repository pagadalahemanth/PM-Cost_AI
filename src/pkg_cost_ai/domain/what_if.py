"""Pure deterministic what-if simulations for packaging cost calculations."""

from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from pkg_cost_ai.domain.cost_calculator import (
    CalculatedCostResult,
    CostCalculationRequest,
    calculate_packaging_cost,
)
from pkg_cost_ai.domain.exceptions import DomainError
from pkg_cost_ai.domain.variance import (
    CalculationLineRecord,
    CalculationRecord,
    VarianceDriver,
    compare_calculations,
)

PRICE_QUANTUM = Decimal("0.0001")
PERCENT_DIVISOR = Decimal("100")


@dataclass(frozen=True)
class RawMaterialPriceShock:
    material_code: str
    pct_change: Decimal | None = None
    new_unit_price: Decimal | None = None

    def __post_init__(self) -> None:
        if not self.material_code.strip():
            raise DomainError("A raw-material shock needs a material code.")
        if (self.pct_change is None) == (self.new_unit_price is None):
            raise DomainError(
                "Provide exactly one of pct_change or new_unit_price."
            )
        if self.pct_change is not None and not self.pct_change.is_finite():
            raise DomainError("pct_change must be finite.")
        if self.new_unit_price is not None and (
            not self.new_unit_price.is_finite() or self.new_unit_price <= 0
        ):
            raise DomainError("new_unit_price must be finite and greater than zero.")


@dataclass(frozen=True)
class CostComponentOverride:
    component_code: str
    new_value: Decimal

    def __post_init__(self) -> None:
        if not self.component_code.strip():
            raise DomainError("A cost-component override needs a component code.")
        if not self.new_value.is_finite() or self.new_value < 0:
            raise DomainError("new_value must be finite and non-negative.")


@dataclass(frozen=True)
class WhatIfScenario:
    scenario_name: str
    raw_material_shocks: tuple[RawMaterialPriceShock, ...] = ()
    component_overrides: tuple[CostComponentOverride, ...] = ()
    threshold_pct: Decimal = Decimal("5.00")

    def __post_init__(self) -> None:
        if not self.scenario_name.strip():
            raise DomainError("scenario_name must not be blank.")
        if not self.threshold_pct.is_finite() or self.threshold_pct < 0:
            raise DomainError("threshold_pct must be finite and non-negative.")
        material_codes = [
            shock.material_code for shock in self.raw_material_shocks
        ]
        if len(material_codes) != len(set(material_codes)):
            raise DomainError("A scenario cannot shock one material more than once.")
        component_codes = [
            override.component_code for override in self.component_overrides
        ]
        if len(component_codes) != len(set(component_codes)):
            raise DomainError(
                "A scenario cannot override one cost component more than once."
            )


@dataclass(frozen=True)
class WhatIfSimulationResult:
    mapping_id: int
    mapping_code: str
    packaging_material_code: str
    effective_on: date
    currency: str
    baseline_total_cost: Decimal
    simulated_total_cost: Decimal
    absolute_delta: Decimal
    percentage_delta: Decimal | None
    breached_threshold: bool
    baseline_result: CalculatedCostResult
    simulated_result: CalculatedCostResult
    top_drivers: tuple[VarianceDriver, ...]


def apply_scenario_to_request(
    request: CostCalculationRequest,
    scenario: WhatIfScenario,
) -> CostCalculationRequest:
    """Return a copied request with only matching price/component inputs changed."""
    shocks = {shock.material_code: shock for shock in scenario.raw_material_shocks}
    adjusted_prices = []
    for candidate in request.price_candidates:
        shock = shocks.get(candidate.material_code)
        if shock is None:
            adjusted_prices.append(candidate)
            continue
        if shock.new_unit_price is not None:
            adjusted_price = shock.new_unit_price
        else:
            if shock.pct_change is None:
                raise DomainError(
                    "A raw-material shock needs a percentage or fixed price."
                )
            adjusted_price = candidate.unit_price * (
                Decimal("1") + shock.pct_change / PERCENT_DIVISOR
            )
        adjusted_price = adjusted_price.quantize(
            PRICE_QUANTUM,
            rounding=ROUND_HALF_UP,
        )
        if not adjusted_price.is_finite() or adjusted_price <= 0:
            raise DomainError(
                f"The scenario produces a non-positive price for "
                f"{candidate.material_code}."
            )
        adjusted_prices.append(replace(candidate, unit_price=adjusted_price))

    overrides = {
        override.component_code: override
        for override in scenario.component_overrides
    }
    adjusted_components = tuple(
        replace(component, value=overrides[component.component_code].new_value)
        if component.component_code in overrides
        else component
        for component in request.cost_structure_version.components
    )
    adjusted_structure = replace(
        request.cost_structure_version,
        components=adjusted_components,
    )
    return replace(
        request,
        price_candidates=tuple(adjusted_prices),
        cost_structure_version=adjusted_structure,
    )


def simulate_packaging_cost(
    request: CostCalculationRequest,
    scenario: WhatIfScenario,
) -> WhatIfSimulationResult:
    """Compare baseline and hypothetical costs with shared variance rules."""
    baseline_result = calculate_packaging_cost(request)
    simulated_request = apply_scenario_to_request(request, scenario)
    simulated_result = calculate_packaging_cost(simulated_request)
    comparison = compare_calculations(
        _calculation_record(request, baseline_result, 0),
        _calculation_record(simulated_request, simulated_result, 1),
        threshold_pct=scenario.threshold_pct,
    )
    return WhatIfSimulationResult(
        mapping_id=request.mapping_id,
        mapping_code=request.mapping_code,
        packaging_material_code=request.packaging_material_code,
        effective_on=request.effective_on,
        currency=baseline_result.currency,
        baseline_total_cost=baseline_result.total_cost,
        simulated_total_cost=simulated_result.total_cost,
        absolute_delta=comparison.absolute_delta,
        percentage_delta=comparison.percentage_delta,
        breached_threshold=comparison.breached_threshold,
        baseline_result=baseline_result,
        simulated_result=simulated_result,
        top_drivers=comparison.drivers[:5],
    )


def _calculation_record(
    request: CostCalculationRequest,
    result: CalculatedCostResult,
    calculation_id: int,
) -> CalculationRecord:
    return CalculationRecord(
        calculation_id=calculation_id,
        mapping_id=request.mapping_id,
        mapping_code=request.mapping_code,
        packaging_material_code=request.packaging_material_code,
        packaging_description=request.packaging_description,
        site_code=request.site_code,
        supplier_code=request.supplier_code,
        recipe_version_id=result.recipe_version_id,
        cost_structure_version_id=result.cost_structure_version_id,
        effective_on=result.effective_on,
        total_cost=result.total_cost,
        currency=result.currency,
        input_snapshot=result.input_snapshot,
        lines=tuple(
            CalculationLineRecord(
                line_number=line.line_number,
                component_type=line.component_type,
                description_snapshot=line.description_snapshot,
                quantity=line.quantity,
                unit_of_measure=line.unit_of_measure,
                unit_rate=line.unit_rate,
                amount=line.amount,
                recipe_component_id=line.recipe_component_id,
                raw_material_price_id=line.raw_material_price_id,
                cost_structure_component_id=line.cost_structure_component_id,
                line_snapshot=line.line_snapshot,
            )
            for line in result.lines
        ),
    )
