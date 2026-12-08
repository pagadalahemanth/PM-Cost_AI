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
)
from pkg_cost_ai.domain.exceptions import DomainError
from pkg_cost_ai.domain.what_if import (
    CostComponentOverride,
    RawMaterialPriceShock,
    WhatIfScenario,
    apply_scenario_to_request,
    simulate_packaging_cost,
)


def make_request() -> CostCalculationRequest:
    effective_from = date(2026, 1, 1)
    return CostCalculationRequest(
        mapping_id=500,
        mapping_code="MAP-SYN-001",
        packaging_material_id=600,
        packaging_material_code="PKG-SYN-001",
        packaging_description="Synthetic pouch",
        finished_uom="EA",
        business_unit_id=800,
        business_unit_code="BU-SYN-001",
        site_id=90,
        site_code="SITE-SYN-001",
        supplier_id=70,
        supplier_code="SUP-SYN-001",
        effective_on=date(2026, 2, 1),
        recipe_version=RecipeVersionInput(
            recipe_version_id=100,
            recipe_id=50,
            recipe_code="REC-SYN-001",
            recipe_name="Synthetic recipe",
            version_number=1,
            status="ACTIVE",
            effective_from=effective_from,
            effective_to=None,
            components=(
                RecipeComponentInput(
                    recipe_component_id=1,
                    raw_material_id=10,
                    material_code="RM-SYN-001",
                    material_name="Synthetic resin",
                    sequence_number=1,
                    percentage=Decimal("100"),
                    target_quantity=None,
                    unit_of_measure="KG",
                ),
            ),
        ),
        cost_structure_version=CostStructureVersionInput(
            cost_structure_version_id=200,
            cost_structure_id=80,
            cost_structure_code="CS-SYN-001",
            cost_structure_name="Synthetic structure",
            version_number=1,
            currency="INR",
            status="ACTIVE",
            effective_from=effective_from,
            effective_to=None,
            components=(
                CostStructureComponentInput(
                    cost_structure_component_id=1000,
                    component_code="RECIPE",
                    component_type="RECIPE",
                    calculation_method="RECIPE_BASIS",
                    value=Decimal("1"),
                    unit_of_measure="KG",
                    recipe_version_id=100,
                    sequence_number=1,
                ),
                CostStructureComponentInput(
                    cost_structure_component_id=1001,
                    component_code="CONVERSION",
                    component_type="CONVERSION",
                    calculation_method="FIXED_AMOUNT",
                    value=Decimal("10"),
                    unit_of_measure="EA",
                    recipe_version_id=None,
                    sequence_number=2,
                ),
            ),
        ),
        price_candidates=(
            RawMaterialPriceCandidate(
                price_id=300,
                raw_material_id=10,
                material_code="RM-SYN-001",
                material_name="Synthetic resin",
                supplier_id=70,
                site_id=None,
                unit_price=Decimal("100.0000"),
                currency="INR",
                unit_of_measure="KG",
                effective_from=effective_from,
                effective_to=None,
            ),
        ),
    )


def test_price_shock_is_deterministic_and_does_not_mutate_baseline_request():
    request = make_request()
    scenario = WhatIfScenario(
        scenario_name="resin increase",
        raw_material_shocks=(
            RawMaterialPriceShock(
                material_code="RM-SYN-001",
                pct_change=Decimal("15.00"),
            ),
        ),
    )

    simulated_request = apply_scenario_to_request(request, scenario)
    result = simulate_packaging_cost(request, scenario)

    assert request.price_candidates[0].unit_price == Decimal("100.0000")
    assert simulated_request.price_candidates[0].unit_price == Decimal("115.0000")
    assert result.baseline_total_cost == Decimal("110.000000")
    assert result.simulated_total_cost == Decimal("125.000000")
    assert result.absolute_delta == Decimal("15.000000")
    assert result.percentage_delta == Decimal("13.64")
    assert result.breached_threshold is True
    assert result.top_drivers[0].driver_key == "RAW_MATERIAL:RM-SYN-001"


def test_component_override_and_absolute_price_override_are_applied():
    request = make_request()
    scenario = WhatIfScenario(
        scenario_name="supplier negotiation",
        raw_material_shocks=(
            RawMaterialPriceShock(
                material_code="RM-SYN-001",
                new_unit_price=Decimal("90.12345"),
            ),
        ),
        component_overrides=(
            CostComponentOverride(
                component_code="CONVERSION",
                new_value=Decimal("12.000000"),
            ),
        ),
    )

    simulated_request = apply_scenario_to_request(request, scenario)
    result = simulate_packaging_cost(request, scenario)

    assert simulated_request.price_candidates[0].unit_price == Decimal("90.1235")
    assert (
        simulated_request.cost_structure_version.components[1].value
        == Decimal("12.000000")
    )
    assert request.cost_structure_version.components[1].value == Decimal("10")
    assert result.simulated_total_cost == Decimal("102.123500")


def test_unmatched_scenario_entries_leave_request_inputs_unchanged():
    request = make_request()
    scenario = WhatIfScenario(
        scenario_name="unrelated scenario",
        raw_material_shocks=(
            RawMaterialPriceShock(
                material_code="RM-SYN-OTHER",
                new_unit_price=Decimal("90"),
            ),
        ),
        component_overrides=(
            CostComponentOverride("FREIGHT", Decimal("5")),
        ),
    )

    adjusted = apply_scenario_to_request(request, scenario)

    assert adjusted.price_candidates == request.price_candidates
    assert (
        adjusted.cost_structure_version.components
        == request.cost_structure_version.components
    )


def test_scenario_rejects_invalid_shocks_overrides_and_duplicate_targets():
    with pytest.raises(DomainError, match="exactly one"):
        RawMaterialPriceShock(
            "RM-SYN-001",
            pct_change=Decimal("10"),
            new_unit_price=Decimal("110"),
        )
    with pytest.raises(DomainError, match="greater than zero"):
        RawMaterialPriceShock("RM-SYN-001", new_unit_price=Decimal("0"))
    with pytest.raises(DomainError, match="non-negative"):
        CostComponentOverride("CONVERSION", Decimal("-1"))
    with pytest.raises(DomainError, match="more than once"):
        WhatIfScenario(
            "duplicate shock",
            raw_material_shocks=(
                RawMaterialPriceShock("RM-SYN-001", pct_change=Decimal("1")),
                RawMaterialPriceShock("RM-SYN-001", pct_change=Decimal("2")),
            ),
        )
    with pytest.raises(DomainError, match="non-positive price"):
        simulate_packaging_cost(
            make_request(),
            WhatIfScenario(
                "price drop",
                raw_material_shocks=(
                    RawMaterialPriceShock(
                        "RM-SYN-001",
                        pct_change=Decimal("-100"),
                    ),
                ),
            ),
        )
