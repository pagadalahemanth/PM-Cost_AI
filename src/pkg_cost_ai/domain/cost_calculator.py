"""Pure Decimal-based costing rules."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from pkg_cost_ai.domain.exceptions import (
    InvalidCostStructureError,
    InvalidRecipeError,
    PriceResolutionError,
)

FORMULA_VERSION = "v1.0.0"
AMOUNT_QUANTUM = Decimal("0.000001")
ONE_HUNDRED = Decimal("100")


@dataclass(frozen=True)
class RawMaterialPriceCandidate:
    price_id: int
    raw_material_id: int
    material_code: str
    material_name: str
    supplier_id: int
    site_id: int | None
    unit_price: Decimal
    currency: str
    unit_of_measure: str
    effective_from: date
    effective_to: date | None


@dataclass(frozen=True)
class RecipeComponentInput:
    recipe_component_id: int
    raw_material_id: int
    material_code: str
    material_name: str
    sequence_number: int
    percentage: Decimal
    target_quantity: Decimal | None
    unit_of_measure: str | None


@dataclass(frozen=True)
class RecipeVersionInput:
    recipe_version_id: int
    recipe_id: int
    recipe_code: str
    recipe_name: str
    version_number: int
    status: str
    effective_from: date
    effective_to: date | None
    components: tuple[RecipeComponentInput, ...]


@dataclass(frozen=True)
class CostStructureComponentInput:
    cost_structure_component_id: int
    component_code: str
    component_type: str
    calculation_method: str
    value: Decimal
    unit_of_measure: str | None
    recipe_version_id: int | None
    sequence_number: int


@dataclass(frozen=True)
class CostStructureVersionInput:
    cost_structure_version_id: int
    cost_structure_id: int
    cost_structure_code: str
    cost_structure_name: str
    version_number: int
    currency: str
    status: str
    effective_from: date
    effective_to: date | None
    components: tuple[CostStructureComponentInput, ...]


@dataclass(frozen=True)
class CostCalculationRequest:
    mapping_id: int
    mapping_code: str
    packaging_material_id: int
    packaging_material_code: str
    packaging_description: str
    finished_uom: str
    business_unit_id: int
    business_unit_code: str
    site_id: int
    site_code: str
    supplier_id: int
    supplier_code: str
    effective_on: date
    recipe_version: RecipeVersionInput
    cost_structure_version: CostStructureVersionInput
    price_candidates: tuple[RawMaterialPriceCandidate, ...]


@dataclass(frozen=True)
class CalculatedLine:
    line_number: int
    component_type: str
    description_snapshot: str
    quantity: Decimal | None
    unit_of_measure: str | None
    unit_rate: Decimal | None
    amount: Decimal
    recipe_component_id: int | None
    raw_material_price_id: int | None
    cost_structure_component_id: int | None
    line_snapshot: dict[str, Any]


@dataclass(frozen=True)
class CalculatedCostResult:
    mapping_id: int
    recipe_version_id: int
    cost_structure_version_id: int
    effective_on: date
    total_cost: Decimal
    currency: str
    formula_version: str
    input_snapshot: dict[str, Any]
    lines: tuple[CalculatedLine, ...]


def quantize_amount(value: Decimal) -> Decimal:
    """Round a Decimal to the six-place costing precision."""
    if not isinstance(value, Decimal):
        raise TypeError("Costing values must be Decimal instances.")
    return value.quantize(AMOUNT_QUANTUM, rounding=ROUND_HALF_UP)


def is_effective_on(
    effective_from: date,
    effective_to: date | None,
    effective_on: date,
) -> bool:
    """Return whether a business date falls in a half-open date interval."""
    return effective_from <= effective_on and (
        effective_to is None or effective_on < effective_to
    )


def resolve_raw_material_price(
    candidates: tuple[RawMaterialPriceCandidate, ...],
    raw_material_id: int,
    supplier_id: int,
    site_id: int,
    currency: str,
    effective_on: date,
) -> RawMaterialPriceCandidate:
    """Resolve one site-specific price, falling back to a global price."""
    eligible = [
        candidate
        for candidate in candidates
        if candidate.raw_material_id == raw_material_id
        and candidate.supplier_id == supplier_id
        and candidate.currency == currency
        and is_effective_on(
            candidate.effective_from,
            candidate.effective_to,
            effective_on,
        )
    ]
    site_matches = [
        candidate for candidate in eligible if candidate.site_id == site_id
    ]
    selected_scope = site_matches or [
        candidate for candidate in eligible if candidate.site_id is None
    ]
    if not selected_scope:
        raise PriceResolutionError(
            f"No effective {currency} price for raw material "
            f"{raw_material_id}, supplier {supplier_id}, and site {site_id}."
        )
    if len(selected_scope) != 1:
        raise PriceResolutionError(
            f"Overlapping effective prices for raw material "
            f"{raw_material_id}, supplier {supplier_id}, and "
            f"{'site ' + str(site_id) if site_matches else 'global'} scope."
        )
    selected = selected_scope[0]
    if selected.unit_price <= 0:
        raise PriceResolutionError(
            f"Price {selected.price_id} must have a positive unit price."
        )
    return selected


def calculate_packaging_cost(
    request: CostCalculationRequest,
) -> CalculatedCostResult:
    """Calculate a packaging cost from immutable, effective-dated inputs."""
    recipe = request.recipe_version
    cost_structure = request.cost_structure_version
    effective_on = request.effective_on

    if recipe.status != "ACTIVE" or not is_effective_on(
        recipe.effective_from, recipe.effective_to, effective_on
    ):
        raise InvalidRecipeError(
            f"Recipe version {recipe.recipe_version_id} is not active "
            f"on {effective_on}."
        )
    if cost_structure.status != "ACTIVE" or not is_effective_on(
        cost_structure.effective_from,
        cost_structure.effective_to,
        effective_on,
    ):
        raise InvalidCostStructureError(
            f"Cost structure version {cost_structure.cost_structure_version_id} "
            f"is not active on {effective_on}."
        )
    if not recipe.components:
        raise InvalidRecipeError("An active recipe version must have components.")
    if any(component.percentage <= 0 for component in recipe.components):
        raise InvalidRecipeError("Recipe component percentages must be positive.")
    if sum(
        (component.percentage for component in recipe.components),
        Decimal("0"),
    ) != ONE_HUNDRED:
        raise InvalidRecipeError("Recipe component percentages must sum to 100.")
    if not cost_structure.components:
        raise InvalidCostStructureError(
            "An active cost structure version must have components."
        )

    recipe_components = [
        component
        for component in cost_structure.components
        if component.component_type == "RECIPE"
    ]
    if (
        len(recipe_components) != 1
        or recipe_components[0].calculation_method != "RECIPE_BASIS"
    ):
        raise InvalidCostStructureError(
            "A cost structure must have exactly one RECIPE_BASIS component."
        )
    recipe_basis = recipe_components[0]
    if recipe_basis.recipe_version_id != recipe.recipe_version_id:
        raise InvalidCostStructureError(
            "The cost structure recipe reference does not match the "
            "requested recipe version."
        )
    if recipe_basis.value <= 0:
        raise InvalidCostStructureError(
            "The recipe-basis quantity must be greater than zero."
        )

    basis_quantity = recipe_basis.value
    ordered_components = sorted(
        cost_structure.components,
        key=lambda component: component.sequence_number,
    )
    lines: list[CalculatedLine] = []
    selected_prices: list[dict[str, Any]] = []
    running_subtotal = Decimal("0")

    for structure_component in ordered_components:
        if structure_component is recipe_basis:
            for recipe_component in sorted(
                recipe.components,
                key=lambda component: component.sequence_number,
            ):
                price = resolve_raw_material_price(
                    request.price_candidates,
                    raw_material_id=recipe_component.raw_material_id,
                    supplier_id=request.supplier_id,
                    site_id=request.site_id,
                    currency=cost_structure.currency,
                    effective_on=effective_on,
                )
                if (
                    recipe_component.unit_of_measure is not None
                    and recipe_component.unit_of_measure != price.unit_of_measure
                ):
                    raise PriceResolutionError(
                        f"Recipe unit {recipe_component.unit_of_measure} does "
                        f"not match price unit {price.unit_of_measure} for "
                        f"raw material {recipe_component.raw_material_id}."
                    )
                if (
                    recipe_basis.unit_of_measure is not None
                    and recipe_basis.unit_of_measure != price.unit_of_measure
                ):
                    raise PriceResolutionError(
                        f"Recipe basis unit {recipe_basis.unit_of_measure} does "
                        f"not match price unit {price.unit_of_measure} for "
                        f"raw material {recipe_component.raw_material_id}."
                    )

                quantity = quantize_amount(
                    basis_quantity
                    * (recipe_component.percentage / ONE_HUNDRED)
                )
                unit_rate = quantize_amount(price.unit_price)
                amount = quantize_amount(quantity * price.unit_price)
                lines.append(
                    CalculatedLine(
                        line_number=len(lines) + 1,
                        component_type="RAW_MATERIAL",
                        description_snapshot=(
                            f"{recipe_component.material_code} - "
                            f"{recipe_component.material_name}"
                        ),
                        quantity=quantity,
                        unit_of_measure=price.unit_of_measure,
                        unit_rate=unit_rate,
                        amount=amount,
                        recipe_component_id=recipe_component.recipe_component_id,
                        raw_material_price_id=price.price_id,
                        cost_structure_component_id=(
                            structure_component.cost_structure_component_id
                        ),
                        line_snapshot={
                            "percentage": str(recipe_component.percentage),
                            "basis_qty": str(basis_quantity),
                            "site_scope": (
                                "SITE" if price.site_id == request.site_id else "GLOBAL"
                            ),
                            "price_id": price.price_id,
                            "unit_price": str(price.unit_price),
                            "currency": price.currency,
                            "material_code": price.material_code,
                            "price_effective_from": price.effective_from.isoformat(),
                            "formula": (
                                "quantity = basis_qty * percentage / 100; "
                                "amount = quantity * unit_price"
                            ),
                        },
                    )
                )
                running_subtotal += amount
                selected_prices.append(
                    {
                        "price_id": price.price_id,
                        "raw_material_id": price.raw_material_id,
                        "unit_price": str(price.unit_price),
                        "currency": price.currency,
                        "unit_of_measure": price.unit_of_measure,
                        "site_id": price.site_id,
                        "effective_from": price.effective_from.isoformat(),
                        "effective_to": (
                            price.effective_to.isoformat()
                            if price.effective_to is not None
                            else None
                        ),
                    }
                )
            continue

        component_type = structure_component.component_type
        method = structure_component.calculation_method
        if component_type not in {
            "CONVERSION",
            "LABOUR",
            "OVERHEAD",
            "WASTAGE",
            "FREIGHT",
        }:
            raise InvalidCostStructureError(
                f"Unsupported cost component type {component_type!r}."
            )
        if method not in {"FIXED_AMOUNT", "RATE_PER_UNIT", "PERCENTAGE_OF_SUBTOTAL"}:
            raise InvalidCostStructureError(
                f"Unsupported calculation method {method!r} for "
                f"component {structure_component.component_code}."
            )
        if structure_component.value < 0:
            raise InvalidCostStructureError(
                f"Component {structure_component.component_code} cannot be negative."
            )

        if method == "FIXED_AMOUNT":
            quantity = quantize_amount(Decimal("1"))
            unit_rate = quantize_amount(structure_component.value)
            amount = unit_rate
            unit_of_measure = (
                structure_component.unit_of_measure or request.finished_uom
            )
            base_subtotal = None
            formula = "amount = configured_value"
        elif method == "RATE_PER_UNIT":
            quantity = quantize_amount(basis_quantity)
            unit_rate = quantize_amount(structure_component.value)
            amount = quantize_amount(basis_quantity * structure_component.value)
            unit_of_measure = (
                structure_component.unit_of_measure or request.finished_uom
            )
            base_subtotal = None
            formula = "amount = basis_qty * configured_rate"
        else:
            quantity = quantize_amount(structure_component.value)
            unit_rate = quantize_amount(running_subtotal)
            amount = quantize_amount(
                running_subtotal * (structure_component.value / ONE_HUNDRED)
            )
            unit_of_measure = structure_component.unit_of_measure or "%"
            base_subtotal = str(running_subtotal)
            formula = "amount = base_subtotal * configured_percentage / 100"

        lines.append(
            CalculatedLine(
                line_number=len(lines) + 1,
                component_type=component_type,
                description_snapshot=structure_component.component_code,
                quantity=quantity,
                unit_of_measure=unit_of_measure,
                unit_rate=unit_rate,
                amount=amount,
                recipe_component_id=None,
                raw_material_price_id=None,
                cost_structure_component_id=(
                    structure_component.cost_structure_component_id
                ),
                line_snapshot={
                    "component_code": structure_component.component_code,
                    "calculation_method": method,
                    "configured_value": str(structure_component.value),
                    "base_subtotal": base_subtotal,
                    "formula": formula,
                },
            )
        )
        running_subtotal += amount

    total_cost = sum((line.amount for line in lines), Decimal("0"))
    input_snapshot = {
        "formula_version": FORMULA_VERSION,
        "mapping": {
            "id": request.mapping_id,
            "code": request.mapping_code,
            "packaging_material_id": request.packaging_material_id,
            "packaging_material_code": request.packaging_material_code,
            "packaging_description": request.packaging_description,
            "finished_uom": request.finished_uom,
            "business_unit_id": request.business_unit_id,
            "business_unit_code": request.business_unit_code,
            "site_id": request.site_id,
            "site_code": request.site_code,
            "supplier_id": request.supplier_id,
            "supplier_code": request.supplier_code,
        },
        "effective_on": effective_on.isoformat(),
        "recipe_version": {
            "id": recipe.recipe_version_id,
            "code": recipe.recipe_code,
            "name": recipe.recipe_name,
            "version_number": recipe.version_number,
            "components": [
                {
                    "id": component.recipe_component_id,
                    "raw_material_id": component.raw_material_id,
                    "material_code": component.material_code,
                    "percentage": str(component.percentage),
                    "target_quantity": (
                        str(component.target_quantity)
                        if component.target_quantity is not None
                        else None
                    ),
                    "unit_of_measure": component.unit_of_measure,
                }
                for component in sorted(
                    recipe.components,
                    key=lambda component: component.sequence_number,
                )
            ],
        },
        "cost_structure_version": {
            "id": cost_structure.cost_structure_version_id,
            "code": cost_structure.cost_structure_code,
            "name": cost_structure.cost_structure_name,
            "version_number": cost_structure.version_number,
            "currency": cost_structure.currency,
            "components": [
                {
                    "id": component.cost_structure_component_id,
                    "code": component.component_code,
                    "type": component.component_type,
                    "calculation_method": component.calculation_method,
                    "value": str(component.value),
                    "unit_of_measure": component.unit_of_measure,
                    "recipe_version_id": component.recipe_version_id,
                    "sequence_number": component.sequence_number,
                }
                for component in ordered_components
            ],
        },
        "resolved_prices": selected_prices,
        "total_cost": str(total_cost),
    }

    return CalculatedCostResult(
        mapping_id=request.mapping_id,
        recipe_version_id=recipe.recipe_version_id,
        cost_structure_version_id=cost_structure.cost_structure_version_id,
        effective_on=effective_on,
        total_cost=total_cost,
        currency=cost_structure.currency,
        formula_version=FORMULA_VERSION,
        input_snapshot=input_snapshot,
        lines=tuple(lines),
    )
