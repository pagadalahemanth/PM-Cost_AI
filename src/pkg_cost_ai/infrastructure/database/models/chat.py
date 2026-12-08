"""Persisted multi-turn copilot sessions and messages."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from pkg_cost_ai.infrastructure.database.base import Base


class ChatSession(Base):
    """A stable UUID address for one copilot conversation."""

    __tablename__ = "chat_session"
    __table_args__ = (
        UniqueConstraint("session_uuid"),
        CheckConstraint(
            "session_uuid ~ '[^[:space:]]'",
            name="uuid_not_blank",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    session_uuid: Mapped[str] = mapped_column(String(36), nullable=False)
    title: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
        default="Costing Copilot Session",
        server_default=text("'Costing Copilot Session'"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ChatMessage(Base):
    """One user or assistant turn with optional structured tool evidence."""

    __tablename__ = "chat_message"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="role_valid"),
        Index("ix_chat_msg_session_time", "session_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger, Identity(always=True), primary_key=True
    )
    session_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("chat_session.id", ondelete="RESTRICT"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    structured_payload: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True
    )
    tool_calls_json: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
