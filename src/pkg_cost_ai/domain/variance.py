"""Pure deterministic cost comparison and variance attribution."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from pkg_cost_ai.domain.cost_calculator import quantize_amount
from pkg_cost_ai.domain.exceptions import DomainError

PERCENT_QUANTUM = Decimal("0.01")
RAW_MATERIAL_TYPE = "RAW_MATERIAL"
CHARGE_TYPES = {
    "CONVERSION",
    "LABOUR",
    "OVERHEAD",
    "WASTAGE",
    "FREIGHT",
}


@dataclass(frozen=True)
class CalculationLineRecord:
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
class CalculationRecord:
    calculation_id: int
    mapping_id: int
    mapping_code: str
    packaging_material_code: str
    packaging_description: str
    site_code: str
    supplier_code: str
    recipe_version_id: int
    cost_structure_version_id: int
    effective_on: date
    total_cost: Decimal
    currency: str
    input_snapshot: dict[str, Any]
    lines: tuple[CalculationLineRecord, ...]


@dataclass(frozen=True)
class VarianceDriver:
    driver_key: str
    component_type: str
    label: str
    previous_amount: Decimal
    current_amount: Decimal
    amount_delta: Decimal
    percentage_delta: Decimal | None
    price_effect: Decimal | None
    quantity_effect: Decimal | None
    evidence: dict[str, Any]


@dataclass(frozen=True)
class VarianceComparisonResult:
    mapping_id: int
    mapping_code: str
    packaging_material_code: str
    baseline_calculation_id: int
    current_calculation_id: int
    baseline_date: date
    current_date: date
    currency: str
    previous_total_cost: Decimal
    current_total_cost: Decimal
    absolute_delta: Decimal
    percentage_delta: Decimal | None
    threshold_pct: Decimal
    breached_threshold: bool
    recipe_version_changed: bool
    cost_structure_version_changed: bool
    drivers: tuple[VarianceDriver, ...]


def quantize_pct(value: Decimal) -> Decimal:
    """Round a percentage to two decimal places using half-up rounding."""
    if not isinstance(value, Decimal):
        raise TypeError("Variance percentages must be Decimal instances.")
    return value.quantize(PERCENT_QUANTUM, rounding=ROUND_HALF_UP)


def _line_key(line: CalculationLineRecord) -> tuple[str, str]:
    if line.component_type == RAW_MATERIAL_TYPE:
        material_code = line.line_snapshot.get("material_code")
        if not material_code:
            material_code = line.description_snapshot.partition(" - ")[0]
        if not material_code:
            raise DomainError(
                f"Raw-material calculation line {line.line_number} has no "
                "stable material code."
            )
        return RAW_MATERIAL_TYPE, str(material_code)

    if line.component_type not in CHARGE_TYPES:
        raise DomainError(
            f"Unsupported calculation line type {line.component_type!r}."
        )
    component_code = line.line_snapshot.get("component_code")
    if not component_code:
        component_code = line.description_snapshot
    if not component_code:
        raise DomainError(
            f"Calculation line {line.line_number} has no stable component code."
        )
    return line.component_type, str(component_code)


def _line_index(
    record: CalculationRecord,
) -> dict[tuple[str, str], CalculationLineRecord]:
    indexed: dict[tuple[str, str], CalculationLineRecord] = {}
    for line in record.lines:
        key = _line_key(line)
        if key in indexed:
            raise DomainError(
                f"Calculation {record.calculation_id} has duplicate variance "
                f"driver key {key!r}."
            )
        indexed[key] = line
    return indexed


def _percentage_delta(
    amount_delta: Decimal,
    previous_amount: Decimal,
) -> Decimal | None:
    if previous_amount == 0:
        return None
    return quantize_pct((amount_delta / previous_amount) * Decimal("100"))


def _validate_reconciliation(record: CalculationRecord) -> None:
    line_total = sum((line.amount for line in record.lines), Decimal("0"))
    if quantize_amount(line_total) != quantize_amount(record.total_cost):
        raise DomainError(
            f"Calculation {record.calculation_id} total does not reconcile "
            "to its detail lines."
        )


def compare_calculations(
    baseline: CalculationRecord,
    current: CalculationRecord,
    threshold_pct: Decimal = Decimal("5.00"),
) -> VarianceComparisonResult:
    """Compare two saved calculations and attribute their rounded cost delta."""
    if baseline.mapping_id != current.mapping_id:
        raise DomainError("Calculations must use the same packaging mapping.")
    if baseline.currency != current.currency:
        raise DomainError("Calculations must use the same currency.")
    if not threshold_pct.is_finite() or threshold_pct < 0:
        raise DomainError("The variance threshold cannot be negative.")
    _validate_reconciliation(baseline)
    _validate_reconciliation(current)

    baseline_lines = _line_index(baseline)
    current_lines = _line_index(current)
    drivers: list[VarianceDriver] = []
    for component_type, business_code in (
        baseline_lines.keys() | current_lines.keys()
    ):
        previous = baseline_lines.get((component_type, business_code))
        latest = current_lines.get((component_type, business_code))
        previous_amount = previous.amount if previous is not None else Decimal("0")
        current_amount = latest.amount if latest is not None else Decimal("0")
        amount_delta = quantize_amount(current_amount - previous_amount)
        price_effect = None
        quantity_effect = None
        evidence: dict[str, Any] = {}

        if previous is not None and latest is not None:
            evidence = {
                "previous_unit_rate": (
                    str(previous.unit_rate)
                    if previous.unit_rate is not None
                    else None
                ),
                "current_unit_rate": (
                    str(latest.unit_rate) if latest.unit_rate is not None else None
                ),
                "previous_qty": (
                    str(previous.quantity) if previous.quantity is not None else None
                ),
                "current_qty": (
                    str(latest.quantity) if latest.quantity is not None else None
                ),
                "previous_price_id": previous.raw_material_price_id,
                "current_price_id": latest.raw_material_price_id,
                "previous_recipe_component_id": previous.recipe_component_id,
                "current_recipe_component_id": latest.recipe_component_id,
                "previous_cost_structure_component_id": (
                    previous.cost_structure_component_id
                ),
                "current_cost_structure_component_id": (
                    latest.cost_structure_component_id
                ),
            }
            if (
                previous.quantity is not None
                and latest.quantity is not None
                and previous.unit_rate is not None
                and latest.unit_rate is not None
            ):
                price_effect = quantize_amount(
                    (latest.unit_rate - previous.unit_rate) * previous.quantity
                )
                quantity_effect = quantize_amount(
                    (latest.quantity - previous.quantity) * latest.unit_rate
                )
                rounding_residual = amount_delta - price_effect - quantity_effect
                if rounding_residual:
                    quantity_effect = quantize_amount(
                        quantity_effect + rounding_residual
                    )

        drivers.append(
            VarianceDriver(
                driver_key=f"{component_type}:{business_code}",
                component_type=component_type,
                label=business_code,
                previous_amount=previous_amount,
                current_amount=current_amount,
                amount_delta=amount_delta,
                percentage_delta=_percentage_delta(
                    amount_delta,
                    previous_amount,
                ),
                price_effect=price_effect,
                quantity_effect=quantity_effect,
                evidence=evidence,
            )
        )

    drivers.sort(
        key=lambda driver: (-abs(driver.amount_delta), driver.driver_key)
    )
    absolute_delta = quantize_amount(current.total_cost - baseline.total_cost)
    percentage_delta = _percentage_delta(absolute_delta, baseline.total_cost)
    return VarianceComparisonResult(
        mapping_id=current.mapping_id,
        mapping_code=current.mapping_code,
        packaging_material_code=current.packaging_material_code,
        baseline_calculation_id=baseline.calculation_id,
        current_calculation_id=current.calculation_id,
        baseline_date=baseline.effective_on,
        current_date=current.effective_on,
        currency=current.currency,
        previous_total_cost=baseline.total_cost,
        current_total_cost=current.total_cost,
        absolute_delta=absolute_delta,
        percentage_delta=percentage_delta,
        threshold_pct=threshold_pct,
        breached_threshold=(
            percentage_delta is not None
            and abs(percentage_delta) > threshold_pct
        ),
        recipe_version_changed=(
            baseline.recipe_version_id != current.recipe_version_id
        ),
        cost_structure_version_changed=(
            baseline.cost_structure_version_id != current.cost_structure_version_id
        ),
        drivers=tuple(drivers),
    )
