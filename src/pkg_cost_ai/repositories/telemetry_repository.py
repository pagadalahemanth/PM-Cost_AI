"""Persistence and aggregate reporting for AI request telemetry."""

from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, sessionmaker

from pkg_cost_ai.core.telemetry import AIRequestTelemetry
from pkg_cost_ai.infrastructure.database.models import AiExecutionLog


class TelemetryRepository:
    """Write privacy-minimized request metrics and read aggregate summaries."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def record_execution(self, telemetry: AIRequestTelemetry) -> None:
        with self._session_factory.begin() as session:
            session.add(
                AiExecutionLog(
                    request_id=telemetry.request_id,
                    endpoint=telemetry.endpoint[:120],
                    model_name=telemetry.model_name,
                    iterations=telemetry.iterations,
                    tool_calls_count=telemetry.tool_calls_count,
                    prompt_tokens=telemetry.prompt_tokens,
                    completion_tokens=telemetry.completion_tokens,
                    estimated_cost_usd=telemetry.estimated_cost_usd,
                    latency_ms=Decimal(str(telemetry.latency_ms)).quantize(
                        Decimal("0.01")
                    ),
                    guardrail_status=telemetry.guardrail_status,
                )
            )

    def get_summary_metrics(self) -> dict[str, Any]:
        override_count = func.coalesce(
            func.sum(
                case(
                    (AiExecutionLog.guardrail_status == "OVERRIDDEN", 1),
                    else_=0,
                )
            ),
            0,
        )
        blocked_count = func.coalesce(
            func.sum(
                case(
                    (AiExecutionLog.guardrail_status == "BLOCKED", 1),
                    else_=0,
                )
            ),
            0,
        )
        with self._session_factory.begin() as session:
            row = session.execute(
                select(
                    func.count(AiExecutionLog.id).label("total_runs"),
                    func.coalesce(func.avg(AiExecutionLog.latency_ms), 0).label(
                        "avg_latency_ms"
                    ),
                    func.coalesce(
                        func.sum(
                            AiExecutionLog.prompt_tokens
                            + AiExecutionLog.completion_tokens
                        ),
                        0,
                    ).label("total_tokens"),
                    func.coalesce(
                        func.sum(AiExecutionLog.estimated_cost_usd),
                        Decimal("0"),
                    ).label("total_estimated_cost_usd"),
                    override_count.label("guardrail_overrides"),
                    blocked_count.label("guardrail_blocks"),
                )
            ).one()
        return {
            "total_runs": int(row.total_runs),
            "avg_latency_ms": float(row.avg_latency_ms),
            "total_tokens": int(row.total_tokens),
            "total_estimated_cost_usd": Decimal(
                str(row.total_estimated_cost_usd)
            ),
            "guardrail_overrides": int(row.guardrail_overrides),
            "guardrail_blocks": int(row.guardrail_blocks),
        }
