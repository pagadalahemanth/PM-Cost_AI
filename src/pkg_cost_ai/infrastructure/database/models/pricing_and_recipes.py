"""Material pricing and recipe models."""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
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
from sqlalchemy.orm import Mapped, mapped_column

from pkg_cost_ai.infrastructure.database.base import Base


class RawMaterialPrice(Base):
    """A supplier price for a raw material over an effective date range."""

    __tablename__ = "raw_material_price"
    __table_args__ = (
        CheckConstraint("unit_price > 0", name="unit_price_positive"),
        CheckConstraint(
            "currency ~ '^[A-Z]{3}$'",
            name="currency_iso_upper",
        ),
        CheckConstraint(
            "unit_of_measure ~ '[^[:space:]]'",
            name="uom_not_blank",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="dates_valid",
        ),
        Index(
            "ix_rm_price_lookup",
            "raw_material_id",
            "supplier_id",
            "site_id",
            "effective_from",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    raw_material_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "raw_material.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    supplier_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("supplier.id", ondelete="RESTRICT"),
        nullable=False,
    )
    site_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("site.id", ondelete="RESTRICT"),
        nullable=True,
    )
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    unit_of_measure: Mapped[str] = mapped_column(String(16), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Recipe(Base):
    """Stable identity for a formulation across its revisions."""

    __tablename__ = "recipe"
    __table_args__ = (
        UniqueConstraint("recipe_code"),
        CheckConstraint("recipe_code ~ '[^[:space:]]'", name="code_not_blank"),
        CheckConstraint("name ~ '[^[:space:]]'", name="name_not_blank"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    recipe_code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class RecipeVersion(Base):
    """An immutable, effective-dated recipe revision."""

    __tablename__ = "recipe_version"
    __table_args__ = (
        UniqueConstraint("recipe_id", "version_number"),
        CheckConstraint("version_number > 0", name="version_positive"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="dates_valid",
        ),
        CheckConstraint(
            "status IN ('DRAFT', 'ACTIVE', 'RETIRED')",
            name="status_valid",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    recipe_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("recipe.id", ondelete="RESTRICT"),
        nullable=False,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="DRAFT", server_default=text("'DRAFT'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class RecipeComponent(Base):
    """A raw-material ingredient in a particular recipe revision."""

    __tablename__ = "recipe_component"
    __table_args__ = (
        UniqueConstraint(
            "recipe_version_id",
            "sequence_number",
            name="uq_recipe_component_version_sequence",
        ),
        UniqueConstraint(
            "recipe_version_id",
            "raw_material_id",
            name="uq_recipe_component_version_material",
        ),
        CheckConstraint("sequence_number > 0", name="seq_positive"),
        CheckConstraint(
            "percentage > 0 AND percentage <= 100",
            name="pct_range",
        ),
        CheckConstraint(
            "target_quantity IS NULL OR target_quantity >= 0",
            name="qty_nonneg",
        ),
        CheckConstraint(
            "unit_of_measure IS NULL OR unit_of_measure ~ '[^[:space:]]'",
            name="uom_not_blank",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    recipe_version_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("recipe_version.id", ondelete="RESTRICT"),
        nullable=False,
    )
    raw_material_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("raw_material.id", ondelete="RESTRICT"),
        nullable=False,
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    percentage: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    target_quantity: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 6), nullable=True
    )
    unit_of_measure: Mapped[str | None] = mapped_column(
        String(16), nullable=True
    )
