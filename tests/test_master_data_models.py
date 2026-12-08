from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    String,
    UniqueConstraint,
)

from pkg_cost_ai.infrastructure.database.base import Base
from pkg_cost_ai.infrastructure.database.models import (
    BusinessUnit,
    PackagingMaterial,
    RawMaterial,
    Site,
    Supplier,
)


EXPECTED_MODELS = {
    "raw_material": (RawMaterial, "material_code"),
    "supplier": (Supplier, "supplier_code"),
    "site": (Site, "site_code"),
    "business_unit": (BusinessUnit, "business_unit_code"),
    "packaging_material": (PackagingMaterial, "material_code"),
}

EXPECTED_STRING_COLUMNS = {
    "raw_material": {
        "material_code": 32,
        "name": 160,
        "category": 40,
        "base_uom": 16,
    },
    "supplier": {"supplier_code": 32, "display_name": 160},
    "site": {"site_code": 32, "name": 160},
    "business_unit": {"business_unit_code": 32, "name": 160},
    "packaging_material": {
        "material_code": 32,
        "description": 200,
        "finished_uom": 16,
    },
}


def test_all_master_models_are_importable_and_registered():
    assert set(EXPECTED_MODELS).issubset(Base.metadata.tables)
    assert all(
        model.__table__.name == table_name
        for table_name, (model, _) in EXPECTED_MODELS.items()
    )


def test_master_models_have_identity_bigint_primary_keys():
    for model, _ in EXPECTED_MODELS.values():
        primary_key = model.__table__.c.id
        assert isinstance(primary_key.type, BigInteger)
        assert primary_key.primary_key
        assert primary_key.identity is not None
        assert primary_key.identity.always


def test_business_codes_are_unique_required_and_nonblank():
    for table_name, (model, code_column) in EXPECTED_MODELS.items():
        table = model.__table__
        column = table.c[code_column]
        assert not column.nullable
        assert any(
            isinstance(constraint, UniqueConstraint)
            and [col.name for col in constraint.columns] == [code_column]
            for constraint in table.constraints
        ), table_name
        assert any(
            constraint.name
            and constraint.name.startswith(f"ck_{table_name}_")
            for constraint in table.constraints
            if isinstance(constraint, CheckConstraint)
        ), table_name


def test_required_columns_and_defaults_are_declared():
    for table_name, (model, _) in EXPECTED_MODELS.items():
        table = model.__table__
        for column_name, length in EXPECTED_STRING_COLUMNS[table_name].items():
            column = table.c[column_name]
            assert isinstance(column.type, String)
            assert column.type.length == length
            assert not column.nullable

        active = table.c.active
        assert isinstance(active.type, Boolean)
        assert not active.nullable
        assert active.default.arg is True
        assert active.server_default is not None

        created_at = table.c.created_at
        assert isinstance(created_at.type, DateTime)
        assert created_at.type.timezone
        assert not created_at.nullable
        assert created_at.server_default is not None
