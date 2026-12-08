"""What-if, knowledge, digest, and persistent copilot routes."""

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pkg_cost_ai.ai.monthly_digest import MonthlyDigestGenerator
from pkg_cost_ai.ai.unified_copilot import UnifiedCopilot
from pkg_cost_ai.api.dependencies import (
    get_knowledge_service,
    get_monthly_digest_generator,
    get_unified_copilot,
    get_what_if_service,
)
from pkg_cost_ai.api.schemas import (
    ChatHistoryResponse,
    CopilotChatRequest,
    CopilotChatResponse,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
    KnowledgeSyncResponse,
    MonthlyDigestRequest,
    MonthlyDigestResponse,
    WhatIfSimulationRequest,
    WhatIfSimulationResponse,
    WhatIfSimulationResultResponse,
)
from pkg_cost_ai.domain.exceptions import DomainError
from pkg_cost_ai.domain.what_if import (
    CostComponentOverride,
    RawMaterialPriceShock,
    WhatIfScenario,
)
from pkg_cost_ai.services.knowledge_service import KnowledgeService
from pkg_cost_ai.services.what_if_service import WhatIfService

router = APIRouter(prefix="/api/v1", tags=["step-5"])
_KNOWLEDGE_DIRECTORY = (
    Path(__file__).resolve().parents[4] / "data" / "synthetic" / "knowledge_docs"
)


@router.post("/what-if/simulations", response_model=WhatIfSimulationResponse)
@router.post("/what-if/simulate", response_model=WhatIfSimulationResponse)
def run_what_if_simulation(
    request: WhatIfSimulationRequest,
    service: WhatIfService = Depends(get_what_if_service),
) -> WhatIfSimulationResponse:
    try:
        scenario = WhatIfScenario(
            scenario_name=request.scenario_name,
            raw_material_shocks=tuple(
                RawMaterialPriceShock(
                    material_code=item.material_code,
                    pct_change=item.pct_change,
                    new_unit_price=item.new_unit_price,
                )
                for item in request.raw_material_shocks
            ),
            component_overrides=tuple(
                CostComponentOverride(
                    component_code=item.component_code,
                    new_value=item.new_value,
                )
                for item in request.component_overrides
            ),
            threshold_pct=request.threshold_pct,
        )
        results = service.simulate(
            effective_on=request.effective_on,
            scenario=scenario,
            mapping_id=request.mapping_id,
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except (DomainError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return WhatIfSimulationResponse(
        results=[
            WhatIfSimulationResultResponse.model_validate(result)
            for result in results
        ]
    )


@router.post("/knowledge/sync", response_model=KnowledgeSyncResponse)
def sync_knowledge_documents(
    service: KnowledgeService = Depends(get_knowledge_service),
) -> KnowledgeSyncResponse:
    return KnowledgeSyncResponse.model_validate(
        service.sync_directory(_KNOWLEDGE_DIRECTORY)
    )


@router.post("/knowledge/search", response_model=KnowledgeSearchResponse)
def search_knowledge(
    request: KnowledgeSearchRequest,
    service: KnowledgeService = Depends(get_knowledge_service),
) -> KnowledgeSearchResponse:
    try:
        results = service.search(
            query_text=request.query,
            top_k=request.top_k,
            category=request.category,
        )
    except (DomainError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return KnowledgeSearchResponse(results=results)


@router.post("/reports/monthly-digest", response_model=MonthlyDigestResponse)
@router.post("/ai/monthly-digest", response_model=MonthlyDigestResponse)
def generate_monthly_digest(
    request: MonthlyDigestRequest,
    generator: MonthlyDigestGenerator = Depends(get_monthly_digest_generator),
) -> MonthlyDigestResponse:
    try:
        return generator.generate(
            baseline_date=request.baseline_date,
            current_date=request.current_date,
            threshold_pct=request.threshold_pct,
        )
    except DomainError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/copilot/chat", response_model=CopilotChatResponse)
@router.post("/ai/chat", response_model=CopilotChatResponse)
def chat_with_copilot(
    request: CopilotChatRequest,
    copilot: UnifiedCopilot = Depends(get_unified_copilot),
) -> CopilotChatResponse:
    try:
        return copilot.chat(
            message=request.message,
            session_uuid=(
                str(request.session_uuid)
                if request.session_uuid is not None
                else None
            ),
        )
    except (DomainError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get(
    "/copilot/chat/{session_uuid}",
    response_model=ChatHistoryResponse,
)
def get_copilot_chat_history(
    session_uuid: UUID,
    copilot: UnifiedCopilot = Depends(get_unified_copilot),
) -> ChatHistoryResponse:
    try:
        return ChatHistoryResponse.model_validate(
            copilot.get_history(str(session_uuid))
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error

