"""Synthetic policy/formula documents and vector-searchable chunks."""

from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from pkg_cost_ai.infrastructure.database.base import Base
from pkg_cost_ai.infrastructure.database.models.ingestion import (
    CATALOG_EMBEDDING_DIM,
)


class KnowledgeDocument(Base):
    """Versioned synthetic policy, formula, or procedure text."""

    __tablename__ = "knowledge_document"
    __table_args__ = (
        UniqueConstraint("doc_code"),
        CheckConstraint(
            "category IN ('FORMULA', 'GOVERNANCE', 'SOP')",
            name="cat_valid",
        ),
        CheckConstraint(
            "doc_code ~ '[^[:space:]]'",
            name="code_not_blank",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    doc_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    version: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="1.0",
        server_default=text("'1.0'"),
    )
    content_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class KnowledgeChunk(Base):
    """An embedded section of a knowledge document."""

    __tablename__ = "knowledge_chunk"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index"),
        CheckConstraint("chunk_index >= 0", name="idx_nonneg"),
        Index(
            "ix_know_chunk_vec",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index(
            "ix_know_chunk_trgm",
            "chunk_text",
            postgresql_using="gin",
            postgresql_ops={"chunk_text": "gin_trgm_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    document_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("knowledge_document.id", ondelete="RESTRICT"),
        nullable=False,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    section_heading: Mapped[str] = mapped_column(String(200), nullable=False)
    chunk_text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(
        Vector(CATALOG_EMBEDDING_DIM), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
