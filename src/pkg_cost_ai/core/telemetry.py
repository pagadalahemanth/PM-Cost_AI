"""Request-scoped AI usage collection and structured operational logging."""

import json
import logging
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP

logger = logging.getLogger("pkg_cost_ai.ai")
_MILLION = Decimal("1000000")
_COST_QUANTUM = Decimal("0.000001")
_MODEL_RATES_USD_PER_MILLION = {
    "gpt-4o-mini": (Decimal("0.15"), Decimal("0.60")),
    "gpt-4o": (Decimal("2.50"), Decimal("10.00")),
    "gpt-4.1-mini": (Decimal("0.40"), Decimal("1.60")),
    "text-embedding-3-small": (Decimal("0.02"), Decimal("0")),
    "text-embedding-3-large": (Decimal("0.13"), Decimal("0")),
}
_GUARDRAIL_STATUSES = {"PASSED", "OVERRIDDEN", "BLOCKED", "ERROR"}


@dataclass
class AIRequestTelemetry:
    request_id: str
    endpoint: str
    provider_calls_count: int = 0
    iterations: int = 0
    tool_calls_count: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    estimated_cost_usd: Decimal = Decimal("0")
    guardrail_status: str = "PASSED"
    model_names: list[str] = field(default_factory=list)

    @property
    def model_name(self) -> str:
        return ", ".join(dict.fromkeys(self.model_names))[:80] or "unknown"


_CURRENT_REQUEST: ContextVar[AIRequestTelemetry | None] = ContextVar(
    "current_ai_request_telemetry",
    default=None,
)


def current_ai_request() -> AIRequestTelemetry | None:
    return _CURRENT_REQUEST.get()


def set_current_ai_request(
    telemetry: AIRequestTelemetry | None,
) -> Token[AIRequestTelemetry | None]:
    return _CURRENT_REQUEST.set(telemetry)


def reset_current_ai_request(
    token: Token[AIRequestTelemetry | None],
) -> None:
    _CURRENT_REQUEST.reset(token)


def record_ai_call_started(
    model_name: str,
    *,
    count_iteration: bool = True,
) -> None:
    telemetry = current_ai_request()
    if telemetry is None:
        return
    telemetry.provider_calls_count += 1
    if count_iteration:
        telemetry.iterations += 1
    normalized_model = model_name.strip() or "unknown"
    if normalized_model not in telemetry.model_names:
        telemetry.model_names.append(normalized_model)


def record_ai_usage(
    model_name: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> None:
    telemetry = current_ai_request()
    if telemetry is None:
        return
    telemetry.prompt_tokens += max(0, prompt_tokens)
    telemetry.completion_tokens += max(0, completion_tokens)
    telemetry.estimated_cost_usd += estimate_token_cost_usd(
        model_name,
        prompt_tokens,
        completion_tokens,
    )


def record_ai_latency(latency_ms: float) -> None:
    telemetry = current_ai_request()
    if telemetry is not None:
        telemetry.latency_ms += max(0.0, latency_ms)


def record_tool_calls(count: int = 1) -> None:
    telemetry = current_ai_request()
    if telemetry is not None:
        telemetry.tool_calls_count += max(0, count)


def set_guardrail_status(status: str) -> None:
    if status not in _GUARDRAIL_STATUSES:
        raise ValueError(f"Unsupported guardrail status: {status}.")
    telemetry = current_ai_request()
    if telemetry is not None:
        telemetry.guardrail_status = status


def estimate_token_cost_usd(
    model_name: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> Decimal:
    """Estimate provider spend using documented per-million-token demo rates."""
    if prompt_tokens < 0 or completion_tokens < 0:
        raise ValueError("Token counts must be non-negative.")
    normalized = model_name.casefold()
    rates = next(
        (
            price
            for known_model, price in _MODEL_RATES_USD_PER_MILLION.items()
            if normalized.startswith(known_model)
        ),
        (Decimal("0"), Decimal("0")),
    )
    estimate = (
        Decimal(prompt_tokens) * rates[0]
        + Decimal(completion_tokens) * rates[1]
    ) / _MILLION
    return estimate.quantize(_COST_QUANTUM, rounding=ROUND_HALF_UP)


def log_ai_event(event: str, **fields: object) -> None:
    """Emit one JSON log record without accepting prompt or credential fields."""
    logger.info(
        json.dumps(
            {"event": event, **fields},
            default=str,
            sort_keys=True,
        )
    )
