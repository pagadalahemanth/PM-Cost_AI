"""create_knowledge_and_chat

Revision ID: e6f3a5c2d901
Revises: b1e7a42c9d30
Create Date: 2026-12-08

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql


revision: str = "e6f3a5c2d901"
down_revision: Union[str, Sequence[str], None] = "b1e7a42c9d30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create knowledge retrieval and persistent chat tables."""
    op.create_table(
        "knowledge_document",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("doc_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column(
            "version",
            sa.String(length=24),
            server_default=sa.text("'1.0'"),
            nullable=False,
        ),
        sa.Column("content_markdown", sa.Text(), nullable=False),
        sa.Column(
            "active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "category IN ('FORMULA', 'GOVERNANCE', 'SOP')",
            name=op.f("ck_knowledge_document_cat_valid"),
        ),
        sa.CheckConstraint(
            "doc_code ~ '[^[:space:]]'",
            name=op.f("ck_knowledge_document_code_not_blank"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_document")),
        sa.UniqueConstraint(
            "doc_code",
            name=op.f("uq_knowledge_document_doc_code"),
        ),
    )
    op.create_table(
        "knowledge_chunk",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("document_id", sa.BigInteger(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("section_heading", sa.String(length=200), nullable=False),
        sa.Column("chunk_text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(1536), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "chunk_index >= 0",
            name=op.f("ck_knowledge_chunk_idx_nonneg"),
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["knowledge_document.id"],
            name=op.f(
                "fk_knowledge_chunk_document_id_knowledge_document"
            ),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_chunk")),
        sa.UniqueConstraint(
            "document_id",
            "chunk_index",
            name=op.f("uq_knowledge_chunk_document_id"),
        ),
    )
    op.create_index(
        "ix_know_chunk_vec",
        "knowledge_chunk",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_index(
        "ix_know_chunk_trgm",
        "knowledge_chunk",
        ["chunk_text"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"chunk_text": "gin_trgm_ops"},
    )
    op.create_table(
        "chat_session",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("session_uuid", sa.String(length=36), nullable=False),
        sa.Column(
            "title",
            sa.String(length=200),
            server_default=sa.text("'Costing Copilot Session'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "session_uuid ~ '[^[:space:]]'",
            name=op.f("ck_chat_session_uuid_not_blank"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_session")),
        sa.UniqueConstraint(
            "session_uuid",
            name=op.f("uq_chat_session_session_uuid"),
        ),
    )
    op.create_table(
        "chat_message",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("session_id", sa.BigInteger(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "structured_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "tool_calls_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('user', 'assistant')",
            name=op.f("ck_chat_message_role_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["chat_session.id"],
            name=op.f("fk_chat_message_session_id_chat_session"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_message")),
    )
    op.create_index(
        "ix_chat_msg_session_time",
        "chat_message",
        ["session_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    """Remove chat and knowledge tables."""
    op.drop_index("ix_chat_msg_session_time", table_name="chat_message")
    op.drop_table("chat_message")
    op.drop_table("chat_session")
    op.drop_index("ix_know_chunk_trgm", table_name="knowledge_chunk")
    op.drop_index("ix_know_chunk_vec", table_name="knowledge_chunk")
    op.drop_table("knowledge_chunk")
    op.drop_table("knowledge_document")
