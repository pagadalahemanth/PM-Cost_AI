"""SQLAlchemy persistence for cost calculation inputs and results."""

from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from pkg_cost_ai.domain.cost_calculator import (
    CalculatedCostResult,
    CostCalculationRequest,
    CostStructureComponentInput,
    CostStructureVersionInput,
    RawMaterialPriceCandidate,
    RecipeComponentInput,
    RecipeVersionInput,
    is_effective_on,
)
from pkg_cost_ai.domain.exceptions import (
    InvalidCostStructureError,
    InvalidMappingError,
    InvalidRecipeError,
)
from pkg_cost_ai.infrastructure.database.models import (
    BusinessUnit,
    CostCalculation,
    CostCalculationLine,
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


class CostingRepository:
    """Loads calculation inputs and writes immutable calculation records."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_mapping_bundle(
        self,
        mapping_id: int,
        effective_on: date,
    ) -> CostCalculationRequest:
        """Load a mapping and all effective inputs needed by the domain layer."""
        mapping = self._session.get(PackagingCostMapping, mapping_id)
        if mapping is None:
            raise InvalidMappingError(f"Packaging cost mapping {mapping_id} was not found.")
        if mapping.status != "ACTIVE" or not is_effective_on(
            mapping.effective_from,
            mapping.effective_to,
            effective_on,
        ):
            raise InvalidMappingError(
                f"Packaging cost mapping {mapping.mapping_code} is not active "
                f"on {effective_on}."
            )

        packaging_material = self._session.get(
            PackagingMaterial, mapping.packaging_material_id
        )
        business_unit = self._session.get(BusinessUnit, mapping.business_unit_id)
        site = self._session.get(Site, mapping.site_id)
        supplier = self._session.get(Supplier, mapping.supplier_id)
        cost_structure_version = self._session.get(
            CostStructureVersion,
            mapping.cost_structure_version_id,
        )
        if any(
            entity is None
            for entity in (
                packaging_material,
                business_unit,
                site,
                supplier,
                cost_structure_version,
            )
        ):
            raise InvalidMappingError(
                f"Packaging cost mapping {mapping.mapping_code} has missing references."
            )
        cost_structure = self._session.get(
            CostStructure,
            cost_structure_version.cost_structure_id,
        )
        if cost_structure is None:
            raise InvalidCostStructureError(
                f"Cost structure {cost_structure_version.cost_structure_id} "
                "was not found."
            )

        structure_components = tuple(
            self._session.scalars(
                select(CostStructureComponent)
                .where(
                    CostStructureComponent.cost_structure_version_id
                    == cost_structure_version.id
                )
                .order_by(CostStructureComponent.sequence_number)
            ).all()
        )
        recipe_basis_components = [
            component
            for component in structure_components
            if component.component_type == "RECIPE"
        ]
        if (
            len(recipe_basis_components) != 1
            or recipe_basis_components[0].calculation_method != "RECIPE_BASIS"
            or recipe_basis_components[0].recipe_version_id is None
        ):
            raise InvalidCostStructureError(
                f"Cost structure version {cost_structure_version.id} must have "
                "exactly one valid recipe-basis component."
            )
        recipe_version_id = recipe_basis_components[0].recipe_version_id
        recipe_version = self._session.get(RecipeVersion, recipe_version_id)
        if recipe_version is None:
            raise InvalidRecipeError(
                f"Recipe version {recipe_version_id} was not found."
            )
        recipe = self._session.get(Recipe, recipe_version.recipe_id)
        if recipe is None:
            raise InvalidRecipeError(
                f"Recipe {recipe_version.recipe_id} was not found."
            )

        recipe_components = tuple(
            self._session.scalars(
                select(RecipeComponent)
                .where(RecipeComponent.recipe_version_id == recipe_version.id)
                .order_by(RecipeComponent.sequence_number)
            ).all()
        )
        raw_material_ids = {component.raw_material_id for component in recipe_components}
        raw_materials = self._session.scalars(
            select(RawMaterial).where(RawMaterial.id.in_(raw_material_ids))
        ).all()
        materials_by_id = {material.id: material for material in raw_materials}
        if len(materials_by_id) != len(raw_material_ids):
            raise InvalidRecipeError(
                f"Recipe version {recipe_version.id} has a missing raw material."
            )

        price_rows = self._session.execute(
            select(RawMaterialPrice, RawMaterial)
            .join(RawMaterial, RawMaterial.id == RawMaterialPrice.raw_material_id)
            .where(
                RawMaterialPrice.raw_material_id.in_(raw_material_ids),
                RawMaterialPrice.supplier_id == mapping.supplier_id,
                or_(
                    RawMaterialPrice.site_id == mapping.site_id,
                    RawMaterialPrice.site_id.is_(None),
                ),
                RawMaterialPrice.effective_from <= effective_on,
                or_(
                    RawMaterialPrice.effective_to.is_(None),
                    effective_on < RawMaterialPrice.effective_to,
                ),
            )
            .order_by(RawMaterialPrice.id)
        ).all()

        return CostCalculationRequest(
            mapping_id=mapping.id,
            mapping_code=mapping.mapping_code,
            packaging_material_id=packaging_material.id,
            packaging_material_code=packaging_material.material_code,
            packaging_description=packaging_material.description,
            finished_uom=packaging_material.finished_uom,
            business_unit_id=business_unit.id,
            business_unit_code=business_unit.business_unit_code,
            site_id=site.id,
            site_code=site.site_code,
            supplier_id=supplier.id,
            supplier_code=supplier.supplier_code,
            effective_on=effective_on,
            recipe_version=RecipeVersionInput(
                recipe_version_id=recipe_version.id,
                recipe_id=recipe.id,
                recipe_code=recipe.recipe_code,
                recipe_name=recipe.name,
                version_number=recipe_version.version_number,
                status=recipe_version.status,
                effective_from=recipe_version.effective_from,
                effective_to=recipe_version.effective_to,
                components=tuple(
                    RecipeComponentInput(
                        recipe_component_id=component.id,
                        raw_material_id=component.raw_material_id,
                        material_code=materials_by_id[
                            component.raw_material_id
                        ].material_code,
                        material_name=materials_by_id[
                            component.raw_material_id
                        ].name,
                        sequence_number=component.sequence_number,
                        percentage=component.percentage,
                        target_quantity=component.target_quantity,
                        unit_of_measure=component.unit_of_measure,
                    )
                    for component in recipe_components
                ),
            ),
            cost_structure_version=CostStructureVersionInput(
                cost_structure_version_id=cost_structure_version.id,
                cost_structure_id=cost_structure.id,
                cost_structure_code=cost_structure.cost_structure_code,
                cost_structure_name=cost_structure.name,
                version_number=cost_structure_version.version_number,
                currency=cost_structure_version.currency,
                status=cost_structure_version.status,
                effective_from=cost_structure_version.effective_from,
                effective_to=cost_structure_version.effective_to,
                components=tuple(
                    CostStructureComponentInput(
                        cost_structure_component_id=component.id,
                        component_code=component.component_code,
                        component_type=component.component_type,
                        calculation_method=component.calculation_method,
                        value=component.value,
                        unit_of_measure=component.unit_of_measure,
                        recipe_version_id=component.recipe_version_id,
                        sequence_number=component.sequence_number,
                    )
                    for component in structure_components
                ),
            ),
            price_candidates=tuple(
                RawMaterialPriceCandidate(
                    price_id=price.id,
                    raw_material_id=price.raw_material_id,
                    material_code=material.material_code,
                    material_name=material.name,
                    supplier_id=price.supplier_id,
                    site_id=price.site_id,
                    unit_price=price.unit_price,
                    currency=price.currency,
                    unit_of_measure=price.unit_of_measure,
                    effective_from=price.effective_from,
                    effective_to=price.effective_to,
                )
                for price, material in price_rows
            ),
        )

    def list_active_mappings_for_date(self, effective_on: date) -> list[int]:
        """Return active mappings effective on a business date."""
        return list(
            self._session.scalars(
                select(PackagingCostMapping.id)
                .where(
                    PackagingCostMapping.status == "ACTIVE",
                    PackagingCostMapping.effective_from <= effective_on,
                    or_(
                        PackagingCostMapping.effective_to.is_(None),
                        effective_on < PackagingCostMapping.effective_to,
                    ),
                )
                .order_by(PackagingCostMapping.id)
            ).all()
        )

    def save_calculation(
        self,
        result: CalculatedCostResult,
    ) -> CostCalculation:
        """Persist a calculation and its detail lines in the current transaction."""
        calculation = CostCalculation(
            mapping_id=result.mapping_id,
            recipe_version_id=result.recipe_version_id,
            cost_structure_version_id=result.cost_structure_version_id,
            effective_on=result.effective_on,
            total_cost=result.total_cost,
            currency=result.currency,
            input_snapshot=result.input_snapshot,
            formula_version=result.formula_version,
        )
        self._session.add(calculation)
        self._session.flush()
        self._session.add_all(
            [
                CostCalculationLine(
                    cost_calculation_id=calculation.id,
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
            ]
        )
        self._session.flush()
        return calculation

    def get_calculations_for_mapping(
        self,
        mapping_id: int,
    ) -> list[CostCalculation]:
        """Return a mapping's history in business-date then creation order."""
        return list(
            self._session.scalars(
                select(CostCalculation)
                .where(CostCalculation.mapping_id == mapping_id)
                .order_by(
                    CostCalculation.effective_on,
                    CostCalculation.calculated_at,
                )
            ).all()
        )
