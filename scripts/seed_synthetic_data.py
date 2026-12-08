"""Seed fictional packaging data and calculate monthly costs."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from pkg_cost_ai.core.database import create_database_engine, create_session_factory
from pkg_cost_ai.infrastructure.database.models import (
    BusinessUnit,
    CostStructure,
    CostStructureComponent,
    CostStructureVersion,
    PackagingCostMapping,
    PackagingMaterial,
    RawMaterial,
    RawMaterialPrice,
    Recipe,
    RecipeComponent,
    RecipeVersion,
    Site,
    Supplier,
)
from pkg_cost_ai.services import CostingService

PRICE_PERIODS = (
    (date(2026, 1, 1), date(2026, 2, 1)),
    (date(2026, 2, 1), date(2026, 3, 1)),
    (date(2026, 3, 1), None),
)

RAW_MATERIAL_DATA = (
    ("RM-SYN-001", "Polyester Film", "FILM", "KG"),
    ("RM-SYN-002", "Polymer Resin", "RESIN", "KG"),
    ("RM-SYN-003", "Barrier Foil", "FOIL", "KG"),
    ("RM-SYN-004", "Laminating Adhesive", "ADHESIVE", "KG"),
    ("RM-SYN-005", "Solvent Ink", "INK", "KG"),
)

BASE_PRICES = {
    "RM-SYN-001": Decimal("100.0000"),
    "RM-SYN-002": Decimal("160.0000"),
    "RM-SYN-003": Decimal("280.0000"),
    "RM-SYN-004": Decimal("220.0000"),
    "RM-SYN-005": Decimal("360.0000"),
}


def _price_periods(base_price: Decimal, material_code: str) -> tuple[Decimal, ...]:
    """Return Jan, Feb, and Mar values with the requested synthetic spike."""
    february_price = base_price * Decimal("1.015")
    march_price = february_price * (
        Decimal("1.15") if material_code == "RM-SYN-002" else Decimal("1.015")
    )
    return base_price, february_price, march_price


def _add_master_data(session: Session) -> dict[str, dict[str, int]]:
    raw_materials = [
        RawMaterial(
            material_code=code,
            name=name,
            category=category,
            base_uom=uom,
        )
        for code, name, category, uom in RAW_MATERIAL_DATA
    ]
    suppliers = [
        Supplier(supplier_code="SUP-SYN-001", display_name="Apex Synthetic Films"),
        Supplier(supplier_code="SUP-SYN-002", display_name="Crest Polymers Ltd"),
    ]
    sites = [
        Site(site_code="SITE-SYN-001", name="North Packaging Plant"),
        Site(site_code="SITE-SYN-002", name="West Packaging Plant"),
    ]
    business_units = [
        BusinessUnit(business_unit_code="BU-SYN-001", name="Beverage Pouches"),
        BusinessUnit(business_unit_code="BU-SYN-002", name="Dry Foods"),
    ]
    packaging_materials = [
        PackagingMaterial(
            material_code="PKG-SYN-001",
            description="Stand-up Beverage Pouch 250g",
            finished_uom="EA",
        ),
        PackagingMaterial(
            material_code="PKG-SYN-002",
            description="High-Barrier Laminate Roll",
            finished_uom="KG",
        ),
        PackagingMaterial(
            material_code="PKG-SYN-003",
            description="Flat Bottom Gusset Bag",
            finished_uom="EA",
        ),
    ]
    session.add_all(
        raw_materials + suppliers + sites + business_units + packaging_materials
    )
    session.flush()

    return {
        "raw_material": {
            item.material_code: item.id for item in raw_materials
        },
        "supplier": {item.supplier_code: item.id for item in suppliers},
        "site": {item.site_code: item.id for item in sites},
        "business_unit": {
            item.business_unit_code: item.id for item in business_units
        },
        "packaging_material": {
            item.material_code: item.id for item in packaging_materials
        },
    }


def _add_prices(session: Session, ids: dict[str, dict[str, int]]) -> None:
    prices = []
    supplier_rates = {
        "SUP-SYN-001": Decimal("1.0000"),
        "SUP-SYN-002": Decimal("1.0300"),
    }
    for supplier_code, supplier_id in ids["supplier"].items():
        supplier_multiplier = supplier_rates[supplier_code]
        for material_code, base_price in BASE_PRICES.items():
            global_prices = _price_periods(
                base_price * supplier_multiplier,
                material_code,
            )
            site_prices = _price_periods(
                base_price * supplier_multiplier * Decimal("1.08"),
                material_code,
            )
            for index, (effective_from, effective_to) in enumerate(PRICE_PERIODS):
                prices.append(
                    RawMaterialPrice(
                        raw_material_id=ids["raw_material"][material_code],
                        supplier_id=supplier_id,
                        site_id=None,
                        unit_price=global_prices[index],
                        currency="INR",
                        unit_of_measure="KG",
                        effective_from=effective_from,
                        effective_to=effective_to,
                    )
                )
                if material_code == "RM-SYN-001":
                    prices.append(
                        RawMaterialPrice(
                            raw_material_id=ids["raw_material"][material_code],
                            supplier_id=supplier_id,
                            site_id=ids["site"]["SITE-SYN-002"],
                            unit_price=site_prices[index],
                            currency="INR",
                            unit_of_measure="KG",
                            effective_from=effective_from,
                            effective_to=effective_to,
                        )
                    )
    session.add_all(prices)


def _add_recipes(
    session: Session,
    ids: dict[str, dict[str, int]],
) -> dict[str, dict[int, int]]:
    recipes = [
        Recipe(recipe_code="REC-SYN-001", name="Beverage pouch laminate"),
        Recipe(recipe_code="REC-SYN-002", name="Dry foods barrier laminate"),
    ]
    session.add_all(recipes)
    session.flush()
    recipe_ids = {recipe.recipe_code: recipe.id for recipe in recipes}

    version_specs = (
        ("REC-SYN-001", 1, date(2026, 1, 1), date(2026, 3, 1)),
        ("REC-SYN-001", 2, date(2026, 3, 1), None),
        ("REC-SYN-002", 1, date(2026, 1, 1), None),
    )
    versions = [
        RecipeVersion(
            recipe_id=recipe_ids[recipe_code],
            version_number=version_number,
            effective_from=effective_from,
            effective_to=effective_to,
            status="ACTIVE",
        )
        for recipe_code, version_number, effective_from, effective_to in version_specs
    ]
    session.add_all(versions)
    session.flush()
    version_ids = {
        (recipe_code, version_number): version.id
        for (recipe_code, version_number, _, _), version in zip(
            version_specs,
            versions,
        )
    }

    ingredient_specs = {
        ("REC-SYN-001", 1): (
            ("RM-SYN-001", "50"),
            ("RM-SYN-002", "35"),
            ("RM-SYN-004", "15"),
        ),
        ("REC-SYN-001", 2): (
            ("RM-SYN-001", "45"),
            ("RM-SYN-002", "40"),
            ("RM-SYN-004", "15"),
        ),
        ("REC-SYN-002", 1): (
            ("RM-SYN-001", "40"),
            ("RM-SYN-003", "30"),
            ("RM-SYN-004", "20"),
            ("RM-SYN-005", "10"),
        ),
    }
    components = []
    for version_key, ingredients in ingredient_specs.items():
        for sequence_number, (material_code, percentage) in enumerate(
            ingredients,
            start=1,
        ):
            components.append(
                RecipeComponent(
                    recipe_version_id=version_ids[version_key],
                    raw_material_id=ids["raw_material"][material_code],
                    sequence_number=sequence_number,
                    percentage=Decimal(percentage),
                    unit_of_measure="KG",
                )
            )
    session.add_all(components)
    session.flush()
    return {
        "recipe": recipe_ids,
        "version": version_ids,
    }


def _make_component(
    version_id: int,
    code: str,
    component_type: str,
    calculation_method: str,
    value: str,
    sequence_number: int,
    recipe_version_id: int | None = None,
    unit_of_measure: str | None = None,
) -> CostStructureComponent:
    return CostStructureComponent(
        cost_structure_version_id=version_id,
        component_code=code,
        component_type=component_type,
        calculation_method=calculation_method,
        value=Decimal(value),
        unit_of_measure=unit_of_measure,
        recipe_version_id=recipe_version_id,
        sequence_number=sequence_number,
    )


def _add_cost_structures(
    session: Session,
    recipe_ids: dict[str, dict[int, int]],
) -> dict[str, dict[int, int]]:
    structures = [
        CostStructure(
            cost_structure_code="CS-SYN-001",
            name="Beverage pouch costing",
        ),
        CostStructure(
            cost_structure_code="CS-SYN-002",
            name="Dry foods roll costing",
        ),
    ]
    session.add_all(structures)
    session.flush()
    structure_ids = {
        structure.cost_structure_code: structure.id for structure in structures
    }

    version_specs = (
        ("CS-SYN-001", 1, date(2026, 1, 1), date(2026, 3, 1)),
        ("CS-SYN-001", 2, date(2026, 3, 1), None),
        ("CS-SYN-002", 1, date(2026, 1, 1), None),
    )
    versions = [
        CostStructureVersion(
            cost_structure_id=structure_ids[code],
            version_number=version_number,
            effective_from=effective_from,
            effective_to=effective_to,
            currency="INR",
            status="ACTIVE",
        )
        for code, version_number, effective_from, effective_to in version_specs
    ]
    session.add_all(versions)
    session.flush()
    version_ids = {
        (code, version_number): version.id
        for (code, version_number, _, _), version in zip(version_specs, versions)
    }

    version_one = version_ids[("CS-SYN-001", 1)]
    version_two = version_ids[("CS-SYN-001", 2)]
    dry_roll = version_ids[("CS-SYN-002", 1)]
    components = [
        _make_component(
            version_one,
            "RECIPE",
            "RECIPE",
            "RECIPE_BASIS",
            "0.025000",
            1,
            recipe_ids["version"][("REC-SYN-001", 1)],
            "KG",
        ),
        _make_component(
            version_one,
            "CONVERSION",
            "CONVERSION",
            "FIXED_AMOUNT",
            "1.200000",
            2,
            unit_of_measure="EA",
        ),
        _make_component(
            version_one,
            "LABOUR",
            "LABOUR",
            "FIXED_AMOUNT",
            "0.450000",
            3,
            unit_of_measure="EA",
        ),
        _make_component(
            version_one,
            "WASTAGE",
            "WASTAGE",
            "PERCENTAGE_OF_SUBTOTAL",
            "4.000000",
            4,
        ),
        _make_component(
            version_one,
            "FREIGHT",
            "FREIGHT",
            "FIXED_AMOUNT",
            "0.300000",
            5,
            unit_of_measure="EA",
        ),
        _make_component(
            version_two,
            "RECIPE",
            "RECIPE",
            "RECIPE_BASIS",
            "0.025000",
            1,
            recipe_ids["version"][("REC-SYN-001", 2)],
            "KG",
        ),
        _make_component(
            version_two,
            "CONVERSION",
            "CONVERSION",
            "FIXED_AMOUNT",
            "1.350000",
            2,
            unit_of_measure="EA",
        ),
        _make_component(
            version_two,
            "LABOUR",
            "LABOUR",
            "FIXED_AMOUNT",
            "0.450000",
            3,
            unit_of_measure="EA",
        ),
        _make_component(
            version_two,
            "WASTAGE",
            "WASTAGE",
            "PERCENTAGE_OF_SUBTOTAL",
            "4.000000",
            4,
        ),
        _make_component(
            version_two,
            "FREIGHT",
            "FREIGHT",
            "FIXED_AMOUNT",
            "0.300000",
            5,
            unit_of_measure="EA",
        ),
        _make_component(
            dry_roll,
            "RECIPE",
            "RECIPE",
            "RECIPE_BASIS",
            "1.000000",
            1,
            recipe_ids["version"][("REC-SYN-002", 1)],
            "KG",
        ),
        _make_component(
            dry_roll,
            "CONVERSION",
            "CONVERSION",
            "RATE_PER_UNIT",
            "18.500000",
            2,
            unit_of_measure="KG",
        ),
        _make_component(
            dry_roll,
            "OVERHEAD",
            "OVERHEAD",
            "PERCENTAGE_OF_SUBTOTAL",
            "6.000000",
            3,
        ),
    ]
    session.add_all(components)
    return {"structure": structure_ids, "version": version_ids}


def _add_mappings(
    session: Session,
    ids: dict[str, dict[str, int]],
    structure_ids: dict[str, dict[int, int]],
) -> None:
    version_ids = structure_ids["version"]
    session.add_all(
        [
            PackagingCostMapping(
                mapping_code="MAP-SYN-001",
                packaging_material_id=ids["packaging_material"]["PKG-SYN-001"],
                business_unit_id=ids["business_unit"]["BU-SYN-001"],
                site_id=ids["site"]["SITE-SYN-001"],
                supplier_id=ids["supplier"]["SUP-SYN-001"],
                cost_structure_version_id=version_ids[("CS-SYN-001", 1)],
                effective_from=date(2026, 1, 1),
                effective_to=date(2026, 3, 1),
                status="ACTIVE",
            ),
            PackagingCostMapping(
                mapping_code="MAP-SYN-002",
                packaging_material_id=ids["packaging_material"]["PKG-SYN-002"],
                business_unit_id=ids["business_unit"]["BU-SYN-002"],
                site_id=ids["site"]["SITE-SYN-002"],
                supplier_id=ids["supplier"]["SUP-SYN-002"],
                cost_structure_version_id=version_ids[("CS-SYN-002", 1)],
                effective_from=date(2026, 1, 1),
                status="ACTIVE",
            ),
            PackagingCostMapping(
                mapping_code="MAP-SYN-003",
                packaging_material_id=ids["packaging_material"]["PKG-SYN-003"],
                business_unit_id=ids["business_unit"]["BU-SYN-001"],
                site_id=ids["site"]["SITE-SYN-001"],
                supplier_id=ids["supplier"]["SUP-SYN-001"],
                cost_structure_version_id=version_ids[("CS-SYN-001", 2)],
                effective_from=date(2026, 3, 1),
                status="ACTIVE",
            ),
            PackagingCostMapping(
                mapping_code="MAP-SYN-004",
                packaging_material_id=ids["packaging_material"]["PKG-SYN-001"],
                business_unit_id=ids["business_unit"]["BU-SYN-001"],
                site_id=ids["site"]["SITE-SYN-001"],
                supplier_id=ids["supplier"]["SUP-SYN-001"],
                cost_structure_version_id=version_ids[("CS-SYN-001", 2)],
                effective_from=date(2026, 3, 1),
                status="ACTIVE",
            ),
        ]
    )


def seed_synthetic_data(session_factory: sessionmaker[Session]) -> bool:
    """Insert the synthetic master and costing data once."""
    with session_factory.begin() as session:
        existing_id = session.scalar(
            select(RawMaterial.id)
            .where(RawMaterial.material_code == "RM-SYN-001")
            .limit(1)
        )
        if existing_id is not None:
            print("Synthetic dataset already exists; skipping seed.")
            return False

        ids = _add_master_data(session)
        _add_prices(session, ids)
        recipe_ids = _add_recipes(session, ids)
        structure_ids = _add_cost_structures(session, recipe_ids)
        _add_mappings(session, ids, structure_ids)
    return True


def run_seed() -> None:
    engine: Engine = create_database_engine()
    session_factory = create_session_factory(engine)
    try:
        if not seed_synthetic_data(session_factory):
            return
        costing_service = CostingService(session_factory)
        calculation_ids = []
        for effective_on in (
            date(2026, 1, 15),
            date(2026, 2, 15),
            date(2026, 3, 15),
        ):
            calculation_ids.extend(
                costing_service.run_all_active_calculations(effective_on)
            )
        print(
            f"Seeded synthetic data and {len(calculation_ids)} calculations: "
            f"{calculation_ids}"
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    run_seed()
