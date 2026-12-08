"""create_ai_execution_log

Revision ID: f7c19a2e8b41
Revises: e6f3a5c2d901
Create Date: 2026-12-08

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f7c19a2e8b41"
down_revision: Union[str, Sequence[str], None] = "e6f3a5c2d901"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create the compact AI request metrics table."""
    op.create_table(
        "ai_execution_log",
        sa.Column(
            "id",
            sa.BigInteger(),
            sa.Identity(always=True),
            nullable=False,
        ),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("endpoint", sa.String(length=120), nullable=False),
        sa.Column("model_name", sa.String(length=80), nullable=False),
        sa.Column("iterations", sa.Integer(), nullable=False),
        sa.Column(
            "tool_calls_count",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "prompt_tokens",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "completion_tokens",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "estimated_cost_usd",
            sa.Numeric(precision=12, scale=6),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("latency_ms", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "guardrail_status",
            sa.String(length=24),
            server_default=sa.text("'PASSED'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "guardrail_status IN ('PASSED', 'OVERRIDDEN', 'BLOCKED', 'ERROR')",
            name=op.f("ck_ai_execution_log_guard_status_valid"),
        ),
        sa.CheckConstraint(
            "iterations >= 0 AND tool_calls_count >= 0 "
            "AND prompt_tokens >= 0 AND completion_tokens >= 0 "
            "AND latency_ms >= 0 AND estimated_cost_usd >= 0",
            name=op.f("ck_ai_execution_log_metrics_nonnegative"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_execution_log")),
    )
    op.create_index(
        "ix_ai_execution_log_created_at",
        "ai_execution_log",
        ["created_at"],
        unique=False,
    )


def downgrade() -> None:
    """Remove AI request metrics."""
    op.drop_index(
        "ix_ai_execution_log_created_at",
        table_name="ai_execution_log",
    )
    op.drop_table("ai_execution_log")
