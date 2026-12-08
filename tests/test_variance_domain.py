from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from pkg_cost_ai.domain.exceptions import DomainError
from pkg_cost_ai.domain.variance import (
    CalculationLineRecord,
    CalculationRecord,
    compare_calculations,
)


def make_record(
    calculation_id: int,
    total_cost: str,
    lines: tuple[CalculationLineRecord, ...],
    *,
    recipe_version_id: int = 1,
    cost_structure_version_id: int = 1,
    effective_on: date | None = None,
) -> CalculationRecord:
    return CalculationRecord(
        calculation_id=calculation_id,
        mapping_id=50,
        mapping_code="MAP-SYN-001",
        packaging_material_code="PKG-SYN-001",
        packaging_description="Stand-up pouch",
        site_code="SITE-SYN-001",
        supplier_code="SUP-SYN-001",
        recipe_version_id=recipe_version_id,
        cost_structure_version_id=cost_structure_version_id,
        effective_on=effective_on or date(2026, calculation_id, 15),
        total_cost=Decimal(total_cost),
        currency="INR",
        input_snapshot={},
        lines=lines,
    )


def raw_material_line(
    line_number: int,
    material_code: str,
    quantity: str,
    rate: str,
    amount: str,
    price_id: int,
) -> CalculationLineRecord:
    return CalculationLineRecord(
        line_number=line_number,
        component_type="RAW_MATERIAL",
        description_snapshot=f"{material_code} - Synthetic material",
        quantity=Decimal(quantity),
        unit_of_measure="KG",
        unit_rate=Decimal(rate),
        amount=Decimal(amount),
        recipe_component_id=line_number,
        raw_material_price_id=price_id,
        cost_structure_component_id=100,
        line_snapshot={"material_code": material_code},
    )


def test_price_and_quantity_effects_reconcile_through_recipe_change():
    baseline = make_record(
        1,
        "210.000000",
        (
            raw_material_line(
                1,
                "RM-SYN-001",
                "1.000000",
                "100.000000",
                "100.000000",
                10,
            ),
            raw_material_line(
                2,
                "RM-SYN-002",
                "1.000000",
                "100.000000",
                "100.000000",
                12,
            ),
            CalculationLineRecord(
                line_number=3,
                component_type="OVERHEAD",
                description_snapshot="OVERHEAD",
                quantity=Decimal("1.000000"),
                unit_of_measure="EA",
                unit_rate=Decimal("10.000000"),
                amount=Decimal("10.000000"),
                recipe_component_id=None,
                raw_material_price_id=None,
                cost_structure_component_id=200,
                line_snapshot={"component_code": "OVERHEAD"},
            ),
        ),
    )
    current = make_record(
        2,
        "248.000000",
        (
            raw_material_line(
                1,
                "RM-SYN-001",
                "1.000000",
                "110.000000",
                "110.000000",
                11,
            ),
            raw_material_line(
                2,
                "RM-SYN-002",
                "0.900000",
                "120.000000",
                "108.000000",
                13,
            ),
            raw_material_line(
                3,
                "RM-SYN-003",
                "0.100000",
                "200.000000",
                "20.000000",
                14,
            ),
            CalculationLineRecord(
                line_number=4,
                component_type="OVERHEAD",
                description_snapshot="OVERHEAD",
                quantity=Decimal("1.000000"),
                unit_of_measure="EA",
                unit_rate=Decimal("10.000000"),
                amount=Decimal("10.000000"),
                recipe_component_id=None,
                raw_material_price_id=None,
                cost_structure_component_id=201,
                line_snapshot={"component_code": "OVERHEAD"},
            ),
        ),
        recipe_version_id=2,
        cost_structure_version_id=2,
    )

    result = compare_calculations(baseline, current)
    material_driver = next(
        driver
        for driver in result.drivers
        if driver.driver_key == "RAW_MATERIAL:RM-SYN-001"
    )

    assert material_driver.price_effect == Decimal("10.000000")
    assert material_driver.quantity_effect == Decimal("0.000000")
    assert (
        material_driver.price_effect + material_driver.quantity_effect
        == material_driver.amount_delta
    )
    reformed_driver = next(
        driver
        for driver in result.drivers
        if driver.driver_key == "RAW_MATERIAL:RM-SYN-002"
    )
    assert reformed_driver.price_effect == Decimal("20.000000")
    assert reformed_driver.quantity_effect == Decimal("-12.000000")
    assert (
        reformed_driver.price_effect + reformed_driver.quantity_effect
        == reformed_driver.amount_delta
    )
    assert result.recipe_version_changed
    assert result.cost_structure_version_changed
    assert result.absolute_delta == Decimal("38.000000")
    assert (
        sum((driver.amount_delta for driver in result.drivers))
        == result.absolute_delta
    )
    assert list(result.drivers) == sorted(
        result.drivers,
        key=lambda driver: (-abs(driver.amount_delta), driver.driver_key),
    )


@pytest.mark.parametrize(
    ("current_total", "expected_breach"),
    [
        ("105.000000", False),
        ("105.010000", True),
        ("95.000000", False),
        ("94.990000", True),
    ],
)
def test_threshold_boundary_uses_two_decimal_percentage(
    current_total: str,
    expected_breach: bool,
):
    baseline = make_record(
        1,
        "100.000000",
        (raw_material_line(1, "RM-SYN-001", "1", "100", "100", 10),),
    )
    current = make_record(
        2,
        current_total,
        (
            raw_material_line(
                1,
                "RM-SYN-001",
                "1",
                current_total,
                current_total,
                11,
            ),
        ),
    )

    result = compare_calculations(
        baseline,
        current,
        threshold_pct=Decimal("5.00"),
    )

    expected_pct = {
        "105.000000": "5.00",
        "105.010000": "5.01",
        "95.000000": "-5.00",
        "94.990000": "-5.01",
    }[current_total]
    assert result.percentage_delta == Decimal(expected_pct)
    assert result.breached_threshold is expected_breach


def test_comparison_rejects_mismatched_mappings_and_nonreconciling_totals():
    baseline = make_record(
        1,
        "100.000000",
        (raw_material_line(1, "RM-SYN-001", "1", "100", "100", 10),),
    )
    mismatched_mapping = replace(
        make_record(
            2,
            "100.000000",
            (raw_material_line(1, "RM-SYN-001", "1", "100", "100", 11),),
        ),
        mapping_id=51,
    )
    with pytest.raises(DomainError, match="same packaging mapping"):
        compare_calculations(baseline, mismatched_mapping)

    inconsistent_total = replace(baseline, total_cost=Decimal("101.000000"))
    with pytest.raises(DomainError, match="does not reconcile"):
        compare_calculations(inconsistent_total, baseline)
