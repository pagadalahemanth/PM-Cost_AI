"""Independent master-data models for the packaging cost domain."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Identity,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from pkg_cost_ai.infrastructure.database.base import Base


class RawMaterial(Base):
    """A raw material that can be used as a recipe ingredient."""

    __tablename__ = "raw_material"
    __table_args__ = (
        UniqueConstraint("material_code"),
        CheckConstraint(
            "material_code ~ '[^[:space:]]'",
            name="material_code_not_blank",
        ),
        CheckConstraint("name ~ '[^[:space:]]'", name="name_not_blank"),
        CheckConstraint("category ~ '[^[:space:]]'", name="category_not_blank"),
        CheckConstraint("base_uom ~ '[^[:space:]]'", name="base_uom_not_blank"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    material_code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    base_uom: Mapped[str] = mapped_column(String(16), nullable=False)
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Supplier(Base):
    """A fictional supplier identity without contact or banking details."""

    __tablename__ = "supplier"
    __table_args__ = (
        UniqueConstraint("supplier_code"),
        CheckConstraint(
            "supplier_code ~ '[^[:space:]]'",
            name="supplier_code_not_blank",
        ),
        CheckConstraint(
            "display_name ~ '[^[:space:]]'",
            name="display_name_not_blank",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    supplier_code: Mapped[str] = mapped_column(String(32), nullable=False)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Site(Base):
    """A fictional manufacturing or costing location."""

    __tablename__ = "site"
    __table_args__ = (
        UniqueConstraint("site_code"),
        CheckConstraint("site_code ~ '[^[:space:]]'", name="site_code_not_blank"),
        CheckConstraint("name ~ '[^[:space:]]'", name="name_not_blank"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    site_code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class BusinessUnit(Base):
    """A fictional business classification used by cost mappings."""

    __tablename__ = "business_unit"
    __table_args__ = (
        UniqueConstraint("business_unit_code"),
        CheckConstraint(
            "business_unit_code ~ '[^[:space:]]'",
            name="business_unit_code_not_blank",
        ),
        CheckConstraint("name ~ '[^[:space:]]'", name="name_not_blank"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    business_unit_code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PackagingMaterial(Base):
    """A finished packaging item whose cost may later be calculated."""

    __tablename__ = "packaging_material"
    __table_args__ = (
        UniqueConstraint("material_code"),
        CheckConstraint(
            "material_code ~ '[^[:space:]]'",
            name="material_code_not_blank",
        ),
        CheckConstraint(
            "description ~ '[^[:space:]]'",
            name="description_not_blank",
        ),
        CheckConstraint(
            "finished_uom ~ '[^[:space:]]'",
            name="finished_uom_not_blank",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    material_code: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    finished_uom: Mapped[str] = mapped_column(String(16), nullable=False)
    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
