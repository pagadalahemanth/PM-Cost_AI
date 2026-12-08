from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from pkg_cost_ai.core.config import DatabaseConfigurationError, get_database_url
from pkg_cost_ai.infrastructure.database.models import (
    QuoteIngestionBatch,
    RawMaterial,
    RawMaterialPrice,
    Supplier,
)
from pkg_cost_ai.repositories.ingestion_repository import IngestionRepository


@pytest.mark.integration
def test_price_commit_closes_open_interval_and_persists_new_price_atomically():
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
        if not inspect(connection).has_table("quote_ingestion_item"):
            pytest.skip("Apply Alembic migrations before running integration tests.")

        suffix = uuid4().hex[:10]
        start = date(2026, 4, 1)
        with factory.begin() as session:
            material = RawMaterial(
                material_code=f"RM-IT-{suffix}",
                name="Synthetic integration resin",
                category="SYNTHETIC",
                base_uom="KG",
            )
            supplier = Supplier(
                supplier_code=f"SUP-IT-{suffix}",
                display_name="Synthetic integration supplier",
            )
            session.add_all([material, supplier])
            session.flush()
            previous_price = RawMaterialPrice(
                raw_material_id=material.id,
                supplier_id=supplier.id,
                unit_price=Decimal("10.0000"),
                currency="INR",
                unit_of_measure="KG",
                effective_from=date(2025, 1, 1),
            )
            batch = QuoteIngestionBatch(
                source_name="synthetic-integration-quote",
                raw_text="Fictional test quote",
                status="PROCESSED",
            )
            item = QuoteIngestionItem(
                batch=batch,
                line_number=1,
                extracted_material_text=material.name,
                extracted_supplier_text=supplier.display_name,
                extracted_site_text=None,
                unit_price=Decimal("12.0000"),
                currency="INR",
                unit_of_measure="KG",
                effective_from=start,
                effective_to=None,
                matched_raw_material_id=material.id,
                matched_supplier_id=supplier.id,
                matched_site_id=None,
                confidence_score=Decimal("0.9500"),
                candidates_json={},
                review_status="AUTO_MATCHED",
            )
            session.add_all([previous_price, batch])
            session.flush()
            batch_id = batch.id
            previous_price_id = previous_price.id
            material_id = material.id

        with factory.begin() as session:
            batch, committed_item_ids = (
                IngestionRepository(session).commit_approved_items_to_prices(
                    batch_id
                )
            )
            assert batch.status == "COMMITTED"
            assert len(committed_item_ids) == 1

        with factory() as session:
            previous = session.get(RawMaterialPrice, previous_price_id)
            inserted = session.scalar(
                select(RawMaterialPrice)
                .where(
                    RawMaterialPrice.raw_material_id == material_id,
                    RawMaterialPrice.effective_from == start,
                )
                .limit(1)
            )
            assert previous is not None
            assert previous.effective_to == start
            assert inserted is not None
            assert inserted.unit_price == Decimal("12.0000")
    finally:
        outer_transaction.rollback()
        connection.close()
        engine.dispose()
