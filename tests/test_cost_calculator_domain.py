from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from pkg_cost_ai.domain.cost_calculator import (
    CostCalculationRequest,
    CostStructureComponentInput,
    CostStructureVersionInput,
    RawMaterialPriceCandidate,
    RecipeComponentInput,
    RecipeVersionInput,
    calculate_packaging_cost,
    is_effective_on,
    resolve_raw_material_price,
)
from pkg_cost_ai.domain.exceptions import (
    InvalidCostStructureError,
    InvalidRecipeError,
    PriceResolutionError,
)


def make_request() -> CostCalculationRequest:
    effective_from = date(2026, 1, 1)
    recipe_components = (
        RecipeComponentInput(
            recipe_component_id=1,
            raw_material_id=10,
            material_code="RM-SYN-001",
            material_name="Polyester Film",
            sequence_number=1,
            percentage=Decimal("60"),
            target_quantity=None,
            unit_of_measure="KG",
        ),
        RecipeComponentInput(
            recipe_component_id=2,
            raw_material_id=20,
            material_code="RM-SYN-002",
            material_name="Polymer Resin",
            sequence_number=2,
            percentage=Decimal("40"),
            target_quantity=None,
            unit_of_measure="KG",
        ),
    )
    recipe_version = RecipeVersionInput(
        recipe_version_id=100,
        recipe_id=50,
        recipe_code="REC-SYN-001",
        recipe_name="Sample laminate",
        version_number=1,
        status="ACTIVE",
        effective_from=effective_from,
        effective_to=None,
        components=recipe_components,
    )
    structure_components = (
        CostStructureComponentInput(
            cost_structure_component_id=1000,
            component_code="RECIPE",
            component_type="RECIPE",
            calculation_method="RECIPE_BASIS",
            value=Decimal("0.025000"),
            unit_of_measure="KG",
            recipe_version_id=100,
            sequence_number=1,
        ),
        CostStructureComponentInput(
            cost_structure_component_id=1001,
            component_code="CONVERSION",
            component_type="CONVERSION",
            calculation_method="FIXED_AMOUNT",
            value=Decimal("1.200000"),
            unit_of_measure="EA",
            recipe_version_id=None,
            sequence_number=2,
        ),
        CostStructureComponentInput(
            cost_structure_component_id=1002,
            component_code="LABOUR",
            component_type="LABOUR",
            calculation_method="RATE_PER_UNIT",
            value=Decimal("2.000000"),
            unit_of_measure="EA",
            recipe_version_id=None,
            sequence_number=3,
        ),
        CostStructureComponentInput(
            cost_structure_component_id=1003,
            component_code="WASTAGE",
            component_type="WASTAGE",
            calculation_method="PERCENTAGE_OF_SUBTOTAL",
            value=Decimal("10.000000"),
            unit_of_measure=None,
            recipe_version_id=None,
            sequence_number=4,
        ),
    )
    structure_version = CostStructureVersionInput(
        cost_structure_version_id=200,
        cost_structure_id=80,
        cost_structure_code="CS-SYN-001",
        cost_structure_name="Packaging standard",
        version_number=1,
        currency="INR",
        status="ACTIVE",
        effective_from=effective_from,
        effective_to=None,
        components=structure_components,
    )
    prices = (
        RawMaterialPriceCandidate(
            price_id=300,
            raw_material_id=10,
            material_code="RM-SYN-001",
            material_name="Polyester Film",
            supplier_id=70,
            site_id=None,
            unit_price=Decimal("100.0000"),
            currency="INR",
            unit_of_measure="KG",
            effective_from=effective_from,
            effective_to=None,
        ),
        RawMaterialPriceCandidate(
            price_id=301,
            raw_material_id=10,
            material_code="RM-SYN-001",
            material_name="Polyester Film",
            supplier_id=70,
            site_id=90,
            unit_price=Decimal("120.0000"),
            currency="INR",
            unit_of_measure="KG",
            effective_from=effective_from,
            effective_to=None,
        ),
        RawMaterialPriceCandidate(
            price_id=302,
            raw_material_id=20,
            material_code="RM-SYN-002",
            material_name="Polymer Resin",
            supplier_id=70,
            site_id=None,
            unit_price=Decimal("200.0000"),
            currency="INR",
            unit_of_measure="KG",
            effective_from=effective_from,
            effective_to=None,
        ),
    )
    return CostCalculationRequest(
        mapping_id=500,
        mapping_code="MAP-SYN-001",
        packaging_material_id=600,
        packaging_material_code="PKG-SYN-001",
        packaging_description="Stand-up pouch",
        finished_uom="EA",
        business_unit_id=800,
        business_unit_code="BU-SYN-001",
        site_id=90,
        site_code="SITE-SYN-002",
        supplier_id=70,
        supplier_code="SUP-SYN-001",
        effective_on=date(2026, 2, 15),
        recipe_version=recipe_version,
        cost_structure_version=structure_version,
        price_candidates=prices,
    )


def test_calculation_supports_all_methods_and_reconciles_rounded_lines():
    result = calculate_packaging_cost(make_request())

    assert len(result.lines) == 5
    assert [line.component_type for line in result.lines] == [
        "RAW_MATERIAL",
        "RAW_MATERIAL",
        "CONVERSION",
        "LABOUR",
        "WASTAGE",
    ]
    assert result.lines[0].raw_material_price_id == 301
    assert result.lines[0].quantity == Decimal("0.015000")
    assert result.lines[0].amount == Decimal("1.800000")
    assert result.lines[-1].amount == Decimal("0.505000")
    assert result.total_cost == Decimal("5.555000")
    assert result.total_cost == sum(
        (line.amount for line in result.lines),
        Decimal("0"),
    )
    assert result.input_snapshot["resolved_prices"][0]["unit_price"] == "120.0000"


def test_site_price_takes_precedence_over_global_price():
    request = make_request()
    price = resolve_raw_material_price(
        request.price_candidates,
        raw_material_id=10,
        supplier_id=70,
        site_id=90,
        currency="INR",
        effective_on=request.effective_on,
    )

    assert price.price_id == 301


def test_effective_date_interval_is_half_open():
    start = date(2026, 1, 1)
    end = date(2026, 2, 1)

    assert is_effective_on(start, end, start)
    assert is_effective_on(start, end, date(2026, 1, 31))
    assert not is_effective_on(start, end, end)
    assert is_effective_on(start, None, date(2030, 1, 1))


def test_recipe_must_sum_to_one_hundred_percent():
    request = make_request()
    components = (
        request.recipe_version.components[0],
        replace(request.recipe_version.components[1], percentage=Decimal("39")),
    )
    invalid_recipe = replace(request.recipe_version, components=components)

    with pytest.raises(InvalidRecipeError, match="sum to 100"):
        calculate_packaging_cost(replace(request, recipe_version=invalid_recipe))


def test_missing_or_overlapping_effective_prices_are_rejected():
    request = make_request()
    with pytest.raises(PriceResolutionError, match="No effective"):
        resolve_raw_material_price(
            request.price_candidates,
            raw_material_id=999,
            supplier_id=70,
            site_id=90,
            currency="INR",
            effective_on=request.effective_on,
        )

    overlapping_site_price = replace(
        request.price_candidates[1],
        price_id=303,
        unit_price=Decimal("121.0000"),
    )
    with pytest.raises(PriceResolutionError, match="Overlapping"):
        resolve_raw_material_price(
            request.price_candidates + (overlapping_site_price,),
            raw_material_id=10,
            supplier_id=70,
            site_id=90,
            currency="INR",
            effective_on=request.effective_on,
        )


def test_inactive_cost_structure_and_mismatched_recipe_are_rejected():
    request = make_request()
    inactive_structure = replace(
        request.cost_structure_version,
        status="DRAFT",
    )
    with pytest.raises(InvalidCostStructureError, match="not active"):
        calculate_packaging_cost(
            replace(request, cost_structure_version=inactive_structure)
        )

    components = list(request.cost_structure_version.components)
    components[0] = replace(components[0], recipe_version_id=999)
    mismatched_structure = replace(
        request.cost_structure_version,
        components=tuple(components),
    )
    with pytest.raises(InvalidCostStructureError, match="does not match"):
        calculate_packaging_cost(
            replace(request, cost_structure_version=mismatched_structure)
        )
