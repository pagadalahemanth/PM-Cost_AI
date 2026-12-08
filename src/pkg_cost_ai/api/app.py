"""FastAPI application factory."""

import re
import uuid
from time import perf_counter

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from openai import APIError
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from pkg_cost_ai.api.routes.ai_copilot import router as ai_copilot_router
from pkg_cost_ai.api.routes.costing import router as costing_router
from pkg_cost_ai.api.routes.health import router as health_router
from pkg_cost_ai.api.routes.ingestion import router as ingestion_router
from pkg_cost_ai.api.routes.step5 import router as step5_router
from pkg_cost_ai.ai.ingestion import AIResponseError
from pkg_cost_ai.api.dependencies import get_session_factory
from pkg_cost_ai.core.config import (
    AIConfigurationError,
    DatabaseConfigurationError,
)
from pkg_cost_ai.core.telemetry import (
    AIRequestTelemetry,
    log_ai_event,
    reset_current_ai_request,
    set_current_ai_request,
)
from pkg_cost_ai.repositories.telemetry_repository import TelemetryRepository

_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _is_ai_endpoint(path: str) -> bool:
    if path == "/api/v1/ai/metrics":
        return False
    return (
        path.startswith("/api/v1/ai/")
        or path.startswith("/api/v1/copilot/chat")
        or path.startswith("/api/v1/knowledge/")
        or path == "/api/v1/reports/monthly-digest"
        or path == "/api/v1/ingestion/quotes"
        or path == "/api/v1/ingestion/catalog/sync"
    )


def _persist_ai_request(telemetry: AIRequestTelemetry) -> None:
    try:
        TelemetryRepository(get_session_factory()).record_execution(telemetry)
    except (DatabaseConfigurationError, SQLAlchemyError) as error:
        log_ai_event(
            "ai.telemetry_persistence_failed",
            request_id=telemetry.request_id,
            endpoint=telemetry.endpoint,
            error_type=type(error).__name__,
        )
    log_ai_event(
        "ai.execution",
        request_id=telemetry.request_id,
        endpoint=telemetry.endpoint,
        model_name=telemetry.model_name,
        iterations=telemetry.iterations,
        tool_calls_count=telemetry.tool_calls_count,
        prompt_tokens=telemetry.prompt_tokens,
        completion_tokens=telemetry.completion_tokens,
        estimated_cost_usd=telemetry.estimated_cost_usd,
        latency_ms=round(telemetry.latency_ms, 2),
        guardrail_status=telemetry.guardrail_status,
    )


def create_app() -> FastAPI:
    application = FastAPI(
        title="Packaging Cost AI",
        description="Deterministic packaging cost calculations and explanations.",
        version="0.1.0",
    )
    application.include_router(health_router)
    application.include_router(costing_router)
    application.include_router(ai_copilot_router)
    application.include_router(ingestion_router)
    application.include_router(step5_router)

    @application.middleware("http")
    async def attach_request_id_and_record_ai_usage(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        supplied_request_id = request.headers.get("X-Request-ID", "").strip()
        request_id = (
            supplied_request_id
            if _REQUEST_ID_PATTERN.fullmatch(supplied_request_id)
            else str(uuid.uuid4())
        )
        request.state.request_id = request_id
        endpoint = request.url.path
        telemetry = AIRequestTelemetry(
            request_id=request_id,
            endpoint=endpoint,
        )
        token = set_current_ai_request(telemetry)
        started_at = perf_counter()
        response: Response | None = None
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            if _is_ai_endpoint(endpoint):
                if response.status_code >= 500:
                    telemetry.guardrail_status = "ERROR"
                elif response.status_code == 422:
                    telemetry.guardrail_status = "BLOCKED"
            return response
        finally:
            try:
                if response is None and _is_ai_endpoint(endpoint):
                    telemetry.guardrail_status = "ERROR"
                if _is_ai_endpoint(endpoint) and (
                    telemetry.provider_calls_count > 0
                    or telemetry.guardrail_status in {"BLOCKED", "OVERRIDDEN"}
                ):
                    telemetry.latency_ms = (perf_counter() - started_at) * 1000
                    await run_in_threadpool(_persist_ai_request, telemetry)
            finally:
                reset_current_ai_request(token)

    @application.exception_handler(AIConfigurationError)
    async def handle_ai_configuration_error(
        request: Request,
        error: AIConfigurationError,
    ) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(error)})

    @application.exception_handler(DatabaseConfigurationError)
    async def handle_database_configuration_error(
        request: Request,
        error: DatabaseConfigurationError,
    ) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(error)})

    @application.exception_handler(APIError)
    async def handle_llm_provider_error(
        request: Request,
        error: APIError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=502,
            content={"detail": "The configured AI provider failed."},
        )

    @application.exception_handler(AIResponseError)
    async def handle_ai_response_error(
        request: Request,
        error: AIResponseError,
    ) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": str(error)})

    return application


app = create_app()
