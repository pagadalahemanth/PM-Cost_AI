"""Supplier quote ingestion and catalog embedding models."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pgvector.sqlalchemy import Vector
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
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from pkg_cost_ai.infrastructure.database.base import Base

CATALOG_EMBEDDING_DIM = 1536


class CatalogEmbedding(Base):
    """Vector and lexical-search text for one master-data entity."""

    __tablename__ = "catalog_embedding"
    __table_args__ = (
        UniqueConstraint("entity_type", "entity_id"),
        CheckConstraint(
            "entity_type IN ('RAW_MATERIAL', 'SUPPLIER', 'SITE')",
            name="type_valid",
        ),
        CheckConstraint(
            "canonical_text ~ '[^[:space:]]'",
            name="text_not_blank",
        ),
        Index(
            "ix_catalog_emb_vec",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index(
            "ix_catalog_emb_trgm",
            "canonical_text",
            postgresql_using="gin",
            postgresql_ops={"canonical_text": "gin_trgm_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    entity_code: Mapped[str] = mapped_column(String(32), nullable=False)
    canonical_text: Mapped[str] = mapped_column(String(300), nullable=False)
    embedding: Mapped[list[float]] = mapped_column(
        Vector(CATALOG_EMBEDDING_DIM), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class QuoteIngestionBatch(Base):
    """One raw supplier quote and its extracted reviewable lines."""

    __tablename__ = "quote_ingestion_batch"
    __table_args__ = (
        CheckConstraint(
            "source_name ~ '[^[:space:]]'",
            name="source_not_blank",
        ),
        CheckConstraint(
            "status IN ('PROCESSED', 'PARTIAL_REVIEW', 'COMMITTED')",
            name="status_valid",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    source_name: Mapped[str] = mapped_column(String(160), nullable=False)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="PROCESSED",
        server_default=text("'PROCESSED'"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    items: Mapped[list[QuoteIngestionItem]] = relationship(
        back_populates="batch",
        order_by="QuoteIngestionItem.line_number",
    )


class QuoteIngestionItem(Base):
    """An extracted quote line with entity matches and review state."""

    __tablename__ = "quote_ingestion_item"
    __table_args__ = (
        UniqueConstraint("batch_id", "line_number"),
        CheckConstraint("line_number > 0", name="line_num_positive"),
        CheckConstraint("unit_price > 0", name="price_positive"),
        CheckConstraint(
            "currency ~ '^[A-Z]{3}$'",
            name="currency_iso_upper",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from",
            name="dates_valid",
        ),
        CheckConstraint(
            "confidence_score >= 0 AND confidence_score <= 1",
            name="conf_range",
        ),
        CheckConstraint(
            "review_status IN "
            "('AUTO_MATCHED', 'NEEDS_REVIEW', 'APPROVED', 'REJECTED', 'COMMITTED')",
            name="review_valid",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    batch_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("quote_ingestion_batch.id", ondelete="RESTRICT"),
        nullable=False,
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    extracted_material_text: Mapped[str] = mapped_column(
        String(200), nullable=False
    )
    extracted_supplier_text: Mapped[str] = mapped_column(
        String(160), nullable=False
    )
    extracted_site_text: Mapped[str | None] = mapped_column(
        String(160), nullable=True
    )
    unit_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    unit_of_measure: Mapped[str] = mapped_column(String(16), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    matched_raw_material_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("raw_material.id", ondelete="RESTRICT"),
        nullable=True,
    )
    matched_supplier_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("supplier.id", ondelete="RESTRICT"),
        nullable=True,
    )
    matched_site_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("site.id", ondelete="RESTRICT"),
        nullable=True,
    )
    confidence_score: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), nullable=False
    )
    candidates_json: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False
    )
    review_status: Mapped[str] = mapped_column(String(24), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    batch: Mapped[QuoteIngestionBatch] = relationship(back_populates="items")
