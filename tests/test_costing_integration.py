from datetime import date

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from pkg_cost_ai.core.config import DatabaseConfigurationError, get_database_url
from pkg_cost_ai.infrastructure.database.models import (
    CostCalculation,
    CostCalculationLine,
    PackagingCostMapping,
)
from pkg_cost_ai.services import CostingService


@pytest.mark.integration
def test_costing_service_persists_calculation_and_lines_transactionally():
    try:
        engine = create_engine(
            get_database_url(),
            connect_args={"connect_timeout": 3},
            pool_pre_ping=True,
        )
    except DatabaseConfigurationError as error:
        pytest.skip(f"Local PostgreSQL is not configured: {error}")

    try:
        connection = engine.connect()
    except OperationalError as error:
        engine.dispose()
        pytest.skip(f"Local PostgreSQL is not available: {error}")

    outer_transaction = connection.begin()
    factory = sessionmaker(
        bind=connection,
        class_=Session,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    try:
        with factory() as session:
            mapping_id = session.scalar(
                select(PackagingCostMapping.id)
                .where(PackagingCostMapping.mapping_code == "MAP-SYN-001")
                .limit(1)
            )
        if mapping_id is None:
            pytest.skip(
                "Synthetic data is not seeded; run scripts/seed_synthetic_data.py."
            )

        calculation_id = CostingService(factory).run_calculation_for_mapping(
            mapping_id,
            date(2026, 2, 15),
        )
        with factory() as session:
            calculation = session.get(CostCalculation, calculation_id)
            lines = session.scalars(
                select(CostCalculationLine)
                .where(CostCalculationLine.cost_calculation_id == calculation_id)
                .order_by(CostCalculationLine.line_number)
            ).all()

            assert calculation is not None
            assert calculation.total_cost >= 0
            assert calculation.input_snapshot["formula_version"] == "v1.0.0"
            assert lines
            assert sum((line.amount for line in lines)) == calculation.total_cost
    finally:
        outer_transaction.rollback()
        connection.close()
        engine.dispose()
