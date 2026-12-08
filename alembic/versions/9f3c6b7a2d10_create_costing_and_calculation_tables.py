"""create_costing_and_calculation_tables

Revision ID: 9f3c6b7a2d10
Revises: d24d83dc368e
Create Date: 2026-12-08

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "9f3c6b7a2d10"
down_revision: Union[str, Sequence[str], None] = "d24d83dc368e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create pricing, recipe, costing, and calculation tables."""
    op.create_table(
        "cost_structure",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("cost_structure_code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "cost_structure_code ~ '[^[:space:]]'",
            name=op.f("ck_cost_structure_code_not_blank"),
        ),
        sa.CheckConstraint(
            "name ~ '[^[:space:]]'",
            name=op.f("ck_cost_structure_name_not_blank"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cost_structure")),
        sa.UniqueConstraint(
            "cost_structure_code",
            name=op.f("uq_cost_structure_cost_structure_code"),
        ),
    )
    op.create_table(
        "recipe",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("recipe_code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "name ~ '[^[:space:]]'",
            name=op.f("ck_recipe_name_not_blank"),
        ),
        sa.CheckConstraint(
            "recipe_code ~ '[^[:space:]]'",
            name=op.f("ck_recipe_code_not_blank"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recipe")),
        sa.UniqueConstraint(
            "recipe_code",
            name=op.f("uq_recipe_recipe_code"),
        ),
    )
    op.create_table(
        "cost_structure_version",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("cost_structure_id", sa.BigInteger(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default=sa.text("'DRAFT'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "currency ~ '^[A-Z]{3}$'",
            name=op.f("ck_cost_structure_version_currency_iso_upper"),
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'ACTIVE', 'RETIRED')",
            name=op.f("ck_cost_structure_version_status_valid"),
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name=op.f("ck_cost_structure_version_dates_valid"),
        ),
        sa.CheckConstraint(
            "version_number > 0",
            name=op.f("ck_cost_structure_version_version_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["cost_structure_id"],
            ["cost_structure.id"],
            name=op.f(
                "fk_cost_structure_version_cost_structure_id_cost_structure"
            ),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cost_structure_version")),
        sa.UniqueConstraint(
            "cost_structure_id",
            "version_number",
            name=op.f("uq_cost_structure_version_cost_structure_id"),
        ),
    )
    op.create_table(
        "raw_material_price",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("raw_material_id", sa.BigInteger(), nullable=False),
        sa.Column("supplier_id", sa.BigInteger(), nullable=False),
        sa.Column("site_id", sa.BigInteger(), nullable=True),
        sa.Column("unit_price", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("unit_of_measure", sa.String(length=16), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "currency ~ '^[A-Z]{3}$'",
            name=op.f("ck_raw_material_price_currency_iso_upper"),
        ),
        sa.CheckConstraint(
            "unit_of_measure ~ '[^[:space:]]'",
            name=op.f("ck_raw_material_price_uom_not_blank"),
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name=op.f("ck_raw_material_price_dates_valid"),
        ),
        sa.CheckConstraint(
            "unit_price > 0",
            name=op.f("ck_raw_material_price_unit_price_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["raw_material_id"],
            ["raw_material.id"],
            name=op.f(
                "fk_raw_material_price_raw_material_id_raw_material"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["site_id"],
            ["site.id"],
            name=op.f("fk_raw_material_price_site_id_site"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["supplier.id"],
            name=op.f("fk_raw_material_price_supplier_id_supplier"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_raw_material_price")),
    )
    op.create_table(
        "recipe_version",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("recipe_id", sa.BigInteger(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default=sa.text("'DRAFT'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'ACTIVE', 'RETIRED')",
            name=op.f("ck_recipe_version_status_valid"),
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name=op.f("ck_recipe_version_dates_valid"),
        ),
        sa.CheckConstraint(
            "version_number > 0",
            name=op.f("ck_recipe_version_version_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["recipe_id"],
            ["recipe.id"],
            name=op.f("fk_recipe_version_recipe_id_recipe"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recipe_version")),
        sa.UniqueConstraint(
            "recipe_id",
            "version_number",
            name=op.f("uq_recipe_version_recipe_id"),
        ),
    )
    op.create_table(
        "cost_structure_component",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("cost_structure_version_id", sa.BigInteger(), nullable=False),
        sa.Column("component_code", sa.String(length=32), nullable=False),
        sa.Column("component_type", sa.String(length=24), nullable=False),
        sa.Column("calculation_method", sa.String(length=24), nullable=False),
        sa.Column("value", sa.Numeric(precision=18, scale=6), nullable=False),
        sa.Column("unit_of_measure", sa.String(length=16), nullable=True),
        sa.Column("recipe_version_id", sa.BigInteger(), nullable=True),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "(component_type = 'RECIPE' AND recipe_version_id IS NOT NULL) "
            "OR (component_type <> 'RECIPE' AND recipe_version_id IS NULL)",
            name=op.f("ck_cost_structure_component_recipe_ref_rule"),
        ),
        sa.CheckConstraint(
            "calculation_method IN ('RECIPE_BASIS', 'FIXED_AMOUNT', "
            "'RATE_PER_UNIT', 'PERCENTAGE_OF_SUBTOTAL')",
            name=op.f("ck_cost_structure_component_method_valid"),
        ),
        sa.CheckConstraint(
            "component_code ~ '[^[:space:]]'",
            name=op.f("ck_cost_structure_component_code_not_blank"),
        ),
        sa.CheckConstraint(
            "component_type IN ('RECIPE', 'CONVERSION', 'LABOUR', 'OVERHEAD', "
            "'WASTAGE', 'FREIGHT')",
            name=op.f("ck_cost_structure_component_type_valid"),
        ),
        sa.CheckConstraint(
            "unit_of_measure IS NULL OR unit_of_measure ~ '[^[:space:]]'",
            name=op.f("ck_cost_structure_component_uom_not_blank"),
        ),
        sa.CheckConstraint(
            "sequence_number > 0",
            name=op.f("ck_cost_structure_component_seq_positive"),
        ),
        sa.CheckConstraint(
            "value >= 0",
            name=op.f("ck_cost_structure_component_value_nonneg"),
        ),
        sa.ForeignKeyConstraint(
            ["cost_structure_version_id"],
            ["cost_structure_version.id"],
            name="fk_cost_component_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recipe_version_id"],
            ["recipe_version.id"],
            name=op.f(
                "fk_cost_structure_component_recipe_version_id_recipe_version"
            ),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cost_structure_component")),
        sa.UniqueConstraint(
            "cost_structure_version_id",
            "component_code",
            name="uq_cost_component_version_code",
        ),
        sa.UniqueConstraint(
            "cost_structure_version_id",
            "sequence_number",
            name="uq_cost_component_version_sequence",
        ),
    )
    op.create_table(
        "packaging_cost_mapping",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("mapping_code", sa.String(length=32), nullable=False),
        sa.Column("packaging_material_id", sa.BigInteger(), nullable=False),
        sa.Column("business_unit_id", sa.BigInteger(), nullable=False),
        sa.Column("site_id", sa.BigInteger(), nullable=False),
        sa.Column("supplier_id", sa.BigInteger(), nullable=False),
        sa.Column("cost_structure_version_id", sa.BigInteger(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default=sa.text("'DRAFT'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "mapping_code ~ '[^[:space:]]'",
            name=op.f("ck_packaging_cost_mapping_code_not_blank"),
        ),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'ACTIVE', 'RETIRED')",
            name=op.f("ck_packaging_cost_mapping_status_valid"),
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name=op.f("ck_packaging_cost_mapping_dates_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["business_unit_id"],
            ["business_unit.id"],
            name=op.f(
                "fk_packaging_cost_mapping_business_unit_id_business_unit"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["cost_structure_version_id"],
            ["cost_structure_version.id"],
            name="fk_pkg_mapping_cost_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["packaging_material_id"],
            ["packaging_material.id"],
            name="fk_pkg_mapping_packaging_material",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["site_id"],
            ["site.id"],
            name=op.f("fk_packaging_cost_mapping_site_id_site"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["supplier.id"],
            name=op.f("fk_packaging_cost_mapping_supplier_id_supplier"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_packaging_cost_mapping")),
        sa.UniqueConstraint(
            "mapping_code",
            name=op.f("uq_packaging_cost_mapping_mapping_code"),
        ),
    )
    op.create_table(
        "recipe_component",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("recipe_version_id", sa.BigInteger(), nullable=False),
        sa.Column("raw_material_id", sa.BigInteger(), nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("percentage", sa.Numeric(precision=12, scale=6), nullable=False),
        sa.Column("target_quantity", sa.Numeric(precision=18, scale=6), nullable=True),
        sa.Column("unit_of_measure", sa.String(length=16), nullable=True),
        sa.CheckConstraint(
            "unit_of_measure IS NULL OR unit_of_measure ~ '[^[:space:]]'",
            name=op.f("ck_recipe_component_uom_not_blank"),
        ),
        sa.CheckConstraint(
            "percentage > 0 AND percentage <= 100",
            name=op.f("ck_recipe_component_pct_range"),
        ),
        sa.CheckConstraint(
            "sequence_number > 0",
            name=op.f("ck_recipe_component_seq_positive"),
        ),
        sa.CheckConstraint(
            "target_quantity IS NULL OR target_quantity >= 0",
            name=op.f("ck_recipe_component_qty_nonneg"),
        ),
        sa.ForeignKeyConstraint(
            ["raw_material_id"],
            ["raw_material.id"],
            name=op.f("fk_recipe_component_raw_material_id_raw_material"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recipe_version_id"],
            ["recipe_version.id"],
            name=op.f(
                "fk_recipe_component_recipe_version_id_recipe_version"
            ),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recipe_component")),
        sa.UniqueConstraint(
            "recipe_version_id",
            "raw_material_id",
            name="uq_recipe_component_version_material",
        ),
        sa.UniqueConstraint(
            "recipe_version_id",
            "sequence_number",
            name="uq_recipe_component_version_sequence",
        ),
    )
    op.create_table(
        "cost_calculation",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("mapping_id", sa.BigInteger(), nullable=False),
        sa.Column("recipe_version_id", sa.BigInteger(), nullable=False),
        sa.Column("cost_structure_version_id", sa.BigInteger(), nullable=False),
        sa.Column("effective_on", sa.Date(), nullable=False),
        sa.Column("total_cost", sa.Numeric(precision=20, scale=6), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column(
            "input_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("formula_version", sa.String(length=32), nullable=False),
        sa.Column(
            "calculated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "currency ~ '^[A-Z]{3}$'",
            name=op.f("ck_cost_calculation_currency_iso_upper"),
        ),
        sa.CheckConstraint(
            "formula_version ~ '[^[:space:]]'",
            name=op.f("ck_cost_calculation_formula_not_blank"),
        ),
        sa.CheckConstraint(
            "total_cost >= 0",
            name=op.f("ck_cost_calculation_total_nonneg"),
        ),
        sa.ForeignKeyConstraint(
            ["cost_structure_version_id"],
            ["cost_structure_version.id"],
            name="fk_cost_calc_cost_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["mapping_id"],
            ["packaging_cost_mapping.id"],
            name=op.f(
                "fk_cost_calculation_mapping_id_packaging_cost_mapping"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recipe_version_id"],
            ["recipe_version.id"],
            name=op.f(
                "fk_cost_calculation_recipe_version_id_recipe_version"
            ),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cost_calculation")),
    )
    op.create_table(
        "cost_calculation_line",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("cost_calculation_id", sa.BigInteger(), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("component_type", sa.String(length=24), nullable=False),
        sa.Column("description_snapshot", sa.String(length=200), nullable=False),
        sa.Column("quantity", sa.Numeric(precision=18, scale=6), nullable=True),
        sa.Column("unit_of_measure", sa.String(length=16), nullable=True),
        sa.Column("unit_rate", sa.Numeric(precision=18, scale=6), nullable=True),
        sa.Column("amount", sa.Numeric(precision=20, scale=6), nullable=False),
        sa.Column("recipe_component_id", sa.BigInteger(), nullable=True),
        sa.Column("raw_material_price_id", sa.BigInteger(), nullable=True),
        sa.Column("cost_structure_component_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "line_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.CheckConstraint(
            "component_type IN ('RAW_MATERIAL', 'RECIPE', 'CONVERSION', "
            "'LABOUR', 'OVERHEAD', 'WASTAGE', 'FREIGHT')",
            name=op.f("ck_cost_calculation_line_type_valid"),
        ),
        sa.CheckConstraint(
            "description_snapshot ~ '[^[:space:]]'",
            name=op.f("ck_cost_calculation_line_desc_not_blank"),
        ),
        sa.CheckConstraint(
            "line_number > 0",
            name=op.f("ck_cost_calculation_line_line_num_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["cost_calculation_id"],
            ["cost_calculation.id"],
            name=op.f(
                "fk_cost_calculation_line_cost_calculation_id_cost_calculation"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["cost_structure_component_id"],
            ["cost_structure_component.id"],
            name="fk_calc_line_cost_component",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["raw_material_price_id"],
            ["raw_material_price.id"],
            name="fk_calc_line_material_price",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recipe_component_id"],
            ["recipe_component.id"],
            name=op.f(
                "fk_cost_calculation_line_recipe_component_id_recipe_component"
            ),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cost_calculation_line")),
        sa.UniqueConstraint(
            "cost_calculation_id",
            "line_number",
            name=op.f("uq_cost_calculation_line_cost_calculation_id"),
        ),
    )
    op.create_index(
        "ix_rm_price_lookup",
        "raw_material_price",
        ["raw_material_id", "supplier_id", "site_id", "effective_from"],
        unique=False,
    )
    op.create_index(
        "ix_pkg_mapping_scope",
        "packaging_cost_mapping",
        ["packaging_material_id", "business_unit_id", "site_id", "effective_from"],
        unique=False,
    )
    op.create_index(
        "ix_cost_calc_mapping_date",
        "cost_calculation",
        ["mapping_id", "effective_on"],
        unique=False,
    )


def downgrade() -> None:
    """Drop the costing and calculation tables in dependency order."""
    op.drop_table("cost_calculation_line")
    op.drop_table("cost_calculation")
    op.drop_table("recipe_component")
    op.drop_table("packaging_cost_mapping")
    op.drop_table("cost_structure_component")
    op.drop_table("recipe_version")
    op.drop_table("raw_material_price")
    op.drop_table("cost_structure_version")
    op.drop_table("recipe")
    op.drop_table("cost_structure")
