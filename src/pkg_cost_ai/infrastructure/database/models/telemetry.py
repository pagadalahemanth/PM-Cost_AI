"""Persisted AI execution metrics without user prompt contents."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from pkg_cost_ai.infrastructure.database.base import Base


class AiExecutionLog(Base):
    """Aggregated usage and guardrail status for one AI-backed request."""

    __tablename__ = "ai_execution_log"
    __table_args__ = (
        CheckConstraint(
            "guardrail_status IN ('PASSED', 'OVERRIDDEN', 'BLOCKED', 'ERROR')",
            name="guard_status_valid",
        ),
        CheckConstraint(
            "iterations >= 0 AND tool_calls_count >= 0 "
            "AND prompt_tokens >= 0 AND completion_tokens >= 0 "
            "AND latency_ms >= 0 AND estimated_cost_usd >= 0",
            name="metrics_nonnegative",
        ),
        Index("ix_ai_execution_log_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger,
        Identity(always=True),
        primary_key=True,
    )
    request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(120), nullable=False)
    model_name: Mapped[str] = mapped_column(String(80), nullable=False)
    iterations: Mapped[int] = mapped_column(Integer, nullable=False)
    tool_calls_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    prompt_tokens: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    completion_tokens: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    estimated_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6),
        nullable=False,
        default=Decimal("0"),
        server_default=text("0"),
    )
    latency_ms: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    guardrail_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="PASSED",
        server_default=text("'PASSED'"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
