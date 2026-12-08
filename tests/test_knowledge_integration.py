from uuid import uuid4

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from pkg_cost_ai.core.config import DatabaseConfigurationError, get_database_url
from pkg_cost_ai.repositories.knowledge_repository import (
    KnowledgeChunkInput,
    KnowledgeRepository,
)


@pytest.mark.integration
def test_hybrid_knowledge_search_returns_active_document_evidence():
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
        if not inspect(connection).has_table("knowledge_chunk"):
            pytest.skip("Apply Alembic migrations before running integration tests.")

        doc_code = f"SYN-TEST-{uuid4().hex[:10].upper()}"
        embedding = [0.01] * 1536
        with factory.begin() as session:
            KnowledgeRepository(session).upsert_document_with_chunks(
                doc_code=doc_code,
                title="Synthetic test policy",
                category="GOVERNANCE",
                version="1.0",
                content_markdown="# Approval\n\nSynthetic review thresholds.",
                chunks=[
                    KnowledgeChunkInput(
                        section_heading="Approval",
                        chunk_text="Synthetic review thresholds.",
                        embedding=embedding,
                    )
                ],
            )

        with factory.begin() as session:
            results = KnowledgeRepository(session).hybrid_search(
                query_text="review thresholds",
                query_embedding=embedding,
                top_k=3,
                category="GOVERNANCE",
            )

        assert results
        assert results[0]["doc_code"] == doc_code
        assert results[0]["section_heading"] == "Approval"
        assert results[0]["score"]
    finally:
        outer_transaction.rollback()
        connection.close()
        engine.dispose()
