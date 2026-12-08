"""FastAPI providers for database-backed application services."""

from functools import lru_cache

from fastapi import Depends
from sqlalchemy.orm import Session, sessionmaker

from pkg_cost_ai.ai.ingestion import (
    EmbeddingClient,
    OpenAICompatibleEmbeddingClient,
    QuoteExtractor,
)
from pkg_cost_ai.ai.llm_client import OpenAICompatibleClient
from pkg_cost_ai.ai.monthly_digest import MonthlyDigestGenerator
from pkg_cost_ai.ai.tools import VarianceToolSuite
from pkg_cost_ai.ai.unified_copilot import UnifiedCopilot
from pkg_cost_ai.ai.unified_tools import UnifiedCopilotToolSuite
from pkg_cost_ai.ai.variance_copilot import VarianceCopilot
from pkg_cost_ai.core.config import AISettings, get_ai_settings
from pkg_cost_ai.core.database import create_session_factory
from pkg_cost_ai.services import (
    CostingService,
    KnowledgeService,
    QuoteIngestionService,
    VarianceService,
    WhatIfService,
)
from pkg_cost_ai.repositories.telemetry_repository import TelemetryRepository


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    """Create the shared, lazily configured local database session factory."""
    return create_session_factory()


def get_costing_service(
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> CostingService:
    return CostingService(session_factory)


def get_variance_service(
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> VarianceService:
    return VarianceService(session_factory)


def get_what_if_service(
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> WhatIfService:
    return WhatIfService(session_factory)


def get_embedding_client(
    settings: AISettings = Depends(get_ai_settings),
) -> OpenAICompatibleEmbeddingClient:
    return OpenAICompatibleEmbeddingClient(settings)


def get_knowledge_service(
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    embedding_client: EmbeddingClient = Depends(get_embedding_client),
    settings: AISettings = Depends(get_ai_settings),
) -> KnowledgeService:
    return KnowledgeService(
        session_factory,
        embedding_client,
        embedding_dim=settings.embedding_dim,
    )


def get_variance_copilot(
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    settings: AISettings = Depends(get_ai_settings),
) -> VarianceCopilot:
    return VarianceCopilot(
        llm_client=OpenAICompatibleClient(settings),
        tool_suite=VarianceToolSuite(session_factory),
    )


def get_quote_extractor(
    settings: AISettings = Depends(get_ai_settings),
) -> QuoteExtractor:
    return QuoteExtractor(OpenAICompatibleClient(settings))


def get_quote_ingestion_service(
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    quote_extractor: QuoteExtractor = Depends(get_quote_extractor),
    embedding_client: OpenAICompatibleEmbeddingClient = Depends(
        get_embedding_client
    ),
    settings: AISettings = Depends(get_ai_settings),
) -> QuoteIngestionService:
    return QuoteIngestionService(
        session_factory,
        quote_extractor,
        embedding_client,
        embedding_dim=settings.embedding_dim,
    )


def get_monthly_digest_generator(
    variance_service: VarianceService = Depends(get_variance_service),
    knowledge_service: KnowledgeService = Depends(get_knowledge_service),
    settings: AISettings = Depends(get_ai_settings),
) -> MonthlyDigestGenerator:
    return MonthlyDigestGenerator(
        llm_client=OpenAICompatibleClient(settings),
        variance_service=variance_service,
        knowledge_service=knowledge_service,
    )


def get_unified_copilot(
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
    knowledge_service: KnowledgeService = Depends(get_knowledge_service),
    what_if_service: WhatIfService = Depends(get_what_if_service),
    settings: AISettings = Depends(get_ai_settings),
) -> UnifiedCopilot:
    return UnifiedCopilot(
        session_factory=session_factory,
        llm_client=OpenAICompatibleClient(settings),
        tool_suite=UnifiedCopilotToolSuite(
            session_factory,
            knowledge_service,
            what_if_service,
        ),
    )


def get_telemetry_repository(
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> TelemetryRepository:
    return TelemetryRepository(session_factory)
