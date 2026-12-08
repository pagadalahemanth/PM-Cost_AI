"""add_quote_ingestion

Revision ID: b1e7a42c9d30
Revises: 9f3c6b7a2d10
Create Date: 2026-12-10

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql


revision: str = "b1e7a42c9d30"
down_revision: Union[str, Sequence[str], None] = "9f3c6b7a2d10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create catalog search and quote-ingestion tables."""
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.create_table(
        "catalog_embedding",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", sa.BigInteger(), nullable=False),
        sa.Column("entity_code", sa.String(length=32), nullable=False),
        sa.Column("canonical_text", sa.String(length=300), nullable=False),
        sa.Column("embedding", Vector(1536), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "canonical_text ~ '[^[:space:]]'",
            name=op.f("ck_catalog_embedding_text_not_blank"),
        ),
        sa.CheckConstraint(
            "entity_type IN ('RAW_MATERIAL', 'SUPPLIER', 'SITE')",
            name=op.f("ck_catalog_embedding_type_valid"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_catalog_embedding")),
        sa.UniqueConstraint(
            "entity_type",
            "entity_id",
            name=op.f("uq_catalog_embedding_entity_type"),
        ),
    )
    op.create_index(
        "ix_catalog_emb_vec",
        "catalog_embedding",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_index(
        "ix_catalog_emb_trgm",
        "catalog_embedding",
        ["canonical_text"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"canonical_text": "gin_trgm_ops"},
    )
    op.create_table(
        "quote_ingestion_batch",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("source_name", sa.String(length=160), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default=sa.text("'PROCESSED'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source_name ~ '[^[:space:]]'",
            name=op.f("ck_quote_ingestion_batch_source_not_blank"),
        ),
        sa.CheckConstraint(
            "status IN ('PROCESSED', 'PARTIAL_REVIEW', 'COMMITTED')",
            name=op.f("ck_quote_ingestion_batch_status_valid"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quote_ingestion_batch")),
    )
    op.create_table(
        "quote_ingestion_item",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("batch_id", sa.BigInteger(), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("extracted_material_text", sa.String(length=200), nullable=False),
        sa.Column("extracted_supplier_text", sa.String(length=160), nullable=False),
        sa.Column("extracted_site_text", sa.String(length=160), nullable=True),
        sa.Column("unit_price", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("unit_of_measure", sa.String(length=16), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("matched_raw_material_id", sa.BigInteger(), nullable=True),
        sa.Column("matched_supplier_id", sa.BigInteger(), nullable=True),
        sa.Column("matched_site_id", sa.BigInteger(), nullable=True),
        sa.Column("confidence_score", sa.Numeric(precision=5, scale=4), nullable=False),
        sa.Column("candidates_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("review_status", sa.String(length=24), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "confidence_score >= 0 AND confidence_score <= 1",
            name=op.f("ck_quote_ingestion_item_conf_range"),
        ),
        sa.CheckConstraint(
            "currency ~ '^[A-Z]{3}$'",
            name=op.f("ck_quote_ingestion_item_currency_iso_upper"),
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name=op.f("ck_quote_ingestion_item_dates_valid"),
        ),
        sa.CheckConstraint(
            "line_number > 0",
            name=op.f("ck_quote_ingestion_item_line_num_positive"),
        ),
        sa.CheckConstraint(
            "review_status IN "
            "('AUTO_MATCHED', 'NEEDS_REVIEW', 'APPROVED', 'REJECTED', 'COMMITTED')",
            name=op.f("ck_quote_ingestion_item_review_valid"),
        ),
        sa.CheckConstraint(
            "unit_price > 0",
            name=op.f("ck_quote_ingestion_item_price_positive"),
        ),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["quote_ingestion_batch.id"],
            name=op.f(
                "fk_quote_ingestion_item_batch_id_quote_ingestion_batch"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["matched_raw_material_id"],
            ["raw_material.id"],
            name=op.f(
                "fk_quote_ingestion_item_matched_raw_material_id_raw_material"
            ),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["matched_site_id"],
            ["site.id"],
            name=op.f("fk_quote_ingestion_item_matched_site_id_site"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["matched_supplier_id"],
            ["supplier.id"],
            name=op.f(
                "fk_quote_ingestion_item_matched_supplier_id_supplier"
            ),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quote_ingestion_item")),
        sa.UniqueConstraint(
            "batch_id",
            "line_number",
            name=op.f("uq_quote_ingestion_item_batch_id"),
        ),
    )


def downgrade() -> None:
    """Remove ingestion tables while leaving shared extensions installed."""
    op.drop_table("quote_ingestion_item")
    op.drop_table("quote_ingestion_batch")
    op.drop_index("ix_catalog_emb_trgm", table_name="catalog_embedding")
    op.drop_index("ix_catalog_emb_vec", table_name="catalog_embedding")
    op.drop_table("catalog_embedding")
