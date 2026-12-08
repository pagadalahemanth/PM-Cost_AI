"""Cost mappings, calculations, and immutable calculation lines."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from pkg_cost_ai.infrastructure.database.base import Base


class PackagingCostMapping(Base):
    """Associates a finished packaging scope with a costing revision."""

    __tablename__ = "packaging_cost_mapping"
    __table_args__ = (
        UniqueConstraint("mapping_code"),
        CheckConstraint(
            "mapping_code ~ '[^[:space:]]'",
            name="code_not_blank",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="dates_valid",
        ),
        CheckConstraint(
            "status IN ('DRAFT', 'ACTIVE', 'RETIRED')",
            name="status_valid",
        ),
        Index(
            "ix_pkg_mapping_scope",
            "packaging_material_id",
            "business_unit_id",
            "site_id",
            "effective_from",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    mapping_code: Mapped[str] = mapped_column(String(32), nullable=False)
    packaging_material_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "packaging_material.id",
            ondelete="RESTRICT",
            name="fk_pkg_mapping_packaging_material",
        ),
        nullable=False,
    )
    business_unit_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("business_unit.id", ondelete="RESTRICT"),
        nullable=False,
    )
    site_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("site.id", ondelete="RESTRICT"),
        nullable=False,
    )
    supplier_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("supplier.id", ondelete="RESTRICT"),
        nullable=False,
    )
    cost_structure_version_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "cost_structure_version.id",
            ondelete="RESTRICT",
            name="fk_pkg_mapping_cost_version",
        ),
        nullable=False,
    )
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="DRAFT", server_default=text("'DRAFT'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CostCalculation(Base):
    """Immutable result of a deterministic cost calculation."""

    __tablename__ = "cost_calculation"
    __table_args__ = (
        CheckConstraint("total_cost >= 0", name="total_nonneg"),
        CheckConstraint(
            "currency ~ '^[A-Z]{3}$'",
            name="currency_iso_upper",
        ),
        CheckConstraint(
            "formula_version ~ '[^[:space:]]'",
            name="formula_not_blank",
        ),
        Index("ix_cost_calc_mapping_date", "mapping_id", "effective_on"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    mapping_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("packaging_cost_mapping.id", ondelete="RESTRICT"),
        nullable=False,
    )
    recipe_version_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("recipe_version.id", ondelete="RESTRICT"),
        nullable=False,
    )
    cost_structure_version_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "cost_structure_version.id",
            ondelete="RESTRICT",
            name="fk_cost_calc_cost_version",
        ),
        nullable=False,
    )
    effective_on: Mapped[date] = mapped_column(Date, nullable=False)
    total_cost: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    input_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    formula_version: Mapped[str] = mapped_column(String(32), nullable=False)
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CostCalculationLine(Base):
    """An immutable, traceable contribution to a calculated cost."""

    __tablename__ = "cost_calculation_line"
    __table_args__ = (
        UniqueConstraint("cost_calculation_id", "line_number"),
        CheckConstraint("line_number > 0", name="line_num_positive"),
        CheckConstraint(
            "component_type IN ('RAW_MATERIAL', 'RECIPE', 'CONVERSION', 'LABOUR', 'OVERHEAD', 'WASTAGE', 'FREIGHT')",
            name="type_valid",
        ),
        CheckConstraint(
            "description_snapshot ~ '[^[:space:]]'",
            name="desc_not_blank",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    cost_calculation_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("cost_calculation.id", ondelete="RESTRICT"),
        nullable=False,
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    component_type: Mapped[str] = mapped_column(String(24), nullable=False)
    description_snapshot: Mapped[str] = mapped_column(
        String(200), nullable=False
    )
    quantity: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 6), nullable=True
    )
    unit_of_measure: Mapped[str | None] = mapped_column(
        String(16), nullable=True
    )
    unit_rate: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 6), nullable=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    recipe_component_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("recipe_component.id", ondelete="RESTRICT"),
        nullable=True,
    )
    raw_material_price_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "raw_material_price.id",
            ondelete="RESTRICT",
            name="fk_calc_line_material_price",
        ),
        nullable=True,
    )
    cost_structure_component_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey(
            "cost_structure_component.id",
            ondelete="RESTRICT",
            name="fk_calc_line_cost_component",
        ),
        nullable=True,
    )
    line_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
