"""AI-assisted variance explanation route."""

from fastapi import APIRouter, Depends, HTTPException
from openai import APIError

from pkg_cost_ai.ai.variance_copilot import VarianceCopilot
from pkg_cost_ai.api.dependencies import (
    get_telemetry_repository,
    get_variance_copilot,
)
from pkg_cost_ai.api.schemas import (
    AiMetricsResponse,
    CopilotRunResult,
    ExplainVarianceRequest,
)
from pkg_cost_ai.core.config import AIConfigurationError
from pkg_cost_ai.ai.guardrails import (
    GuardrailViolationError,
    InputValidationError,
)
from pkg_cost_ai.repositories.telemetry_repository import TelemetryRepository

router = APIRouter(prefix="/api/v1")


@router.post(
    "/ai/explain-variance",
    response_model=CopilotRunResult,
)
def explain_variance(
    request: ExplainVarianceRequest,
    copilot: VarianceCopilot = Depends(get_variance_copilot),
) -> CopilotRunResult:
    try:
        return copilot.explain(
            request.question,
            request.baseline_date,
            request.current_date,
        )
    except AIConfigurationError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except (InputValidationError, GuardrailViolationError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except APIError as error:
        raise HTTPException(
            status_code=502,
            detail="The configured language-model provider request failed.",
        ) from error


@router.get("/ai/metrics", response_model=AiMetricsResponse)
def get_ai_metrics(
    repository: TelemetryRepository = Depends(get_telemetry_repository),
) -> AiMetricsResponse:
    return AiMetricsResponse.model_validate(repository.get_summary_metrics())
