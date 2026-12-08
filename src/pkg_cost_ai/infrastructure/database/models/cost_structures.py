"""Cost structure and component models."""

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
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from pkg_cost_ai.infrastructure.database.base import Base


class CostStructure(Base):
    """Stable identity for a set of costing rules."""

    __tablename__ = "cost_structure"
    __table_args__ = (
        UniqueConstraint("cost_structure_code"),
        CheckConstraint(
            "cost_structure_code ~ '[^[:space:]]'",
            name="code_not_blank",
        ),
        CheckConstraint("name ~ '[^[:space:]]'", name="name_not_blank"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    cost_structure_code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CostStructureVersion(Base):
    """An immutable, effective-dated costing-rule revision."""

    __tablename__ = "cost_structure_version"
    __table_args__ = (
        UniqueConstraint("cost_structure_id", "version_number"),
        CheckConstraint("version_number > 0", name="version_positive"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="dates_valid",
        ),
        CheckConstraint(
            "currency ~ '^[A-Z]{3}$'",
            name="currency_iso_upper",
        ),
        CheckConstraint(
            "status IN ('DRAFT', 'ACTIVE', 'RETIRED')",
            name="status_valid",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    cost_structure_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("cost_structure.id", ondelete="RESTRICT"),
        nullable=False,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="DRAFT", server_default=text("'DRAFT'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CostStructureComponent(Base):
    """A recipe basis or configured charge in a costing revision."""

    __tablename__ = "cost_structure_component"
    __table_args__ = (
        UniqueConstraint(
            "cost_structure_version_id",
            "component_code",
            name="uq_cost_component_version_code",
        ),
        UniqueConstraint(
            "cost_structure_version_id",
            "sequence_number",
            name="uq_cost_component_version_sequence",
        ),
        CheckConstraint(
            "component_code ~ '[^[:space:]]'",
            name="code_not_blank",
        ),
        CheckConstraint(
            "component_type IN ('RECIPE', 'CONVERSION', 'LABOUR', 'OVERHEAD', 'WASTAGE', 'FREIGHT')",
            name="type_valid",
        ),
        CheckConstraint(
            "calculation_method IN ('RECIPE_BASIS', 'FIXED_AMOUNT', 'RATE_PER_UNIT', 'PERCENTAGE_OF_SUBTOTAL')",
            name="method_valid",
        ),
        CheckConstraint("value >= 0", name="value_nonneg"),
        CheckConstraint("sequence_number > 0", name="seq_positive"),
        CheckConstraint(
            "unit_of_measure IS NULL OR unit_of_measure ~ '[^[:space:]]'",
            name="uom_not_blank",
        ),
        CheckConstraint(
            "(component_type = 'RECIPE' AND recipe_version_id IS NOT NULL) "
            "OR (component_type <> 'RECIPE' AND recipe_version_id IS NULL)",
            name="recipe_ref_rule",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    cost_structure_version_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "cost_structure_version.id",
            ondelete="RESTRICT",
            name="fk_cost_component_version",
        ),
        nullable=False,
    )
    component_code: Mapped[str] = mapped_column(String(32), nullable=False)
    component_type: Mapped[str] = mapped_column(String(24), nullable=False)
    calculation_method: Mapped[str] = mapped_column(String(24), nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    unit_of_measure: Mapped[str | None] = mapped_column(
        String(16), nullable=True
    )
    recipe_version_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("recipe_version.id", ondelete="RESTRICT"),
        nullable=True,
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
