"""Embed and synchronize the bundled fictional knowledge documents."""

from pathlib import Path

from sqlalchemy.engine import Engine

from pkg_cost_ai.ai.ingestion import OpenAICompatibleEmbeddingClient
from pkg_cost_ai.core.config import get_ai_settings
from pkg_cost_ai.core.database import create_database_engine, create_session_factory
from pkg_cost_ai.services.knowledge_service import KnowledgeService

KNOWLEDGE_DIRECTORY = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "synthetic"
    / "knowledge_docs"
)


def run_seed() -> None:
    settings = get_ai_settings()
    engine: Engine = create_database_engine()
    try:
        service = KnowledgeService(
            create_session_factory(engine),
            OpenAICompatibleEmbeddingClient(settings),
            embedding_dim=settings.embedding_dim,
        )
        result = service.sync_directory(KNOWLEDGE_DIRECTORY)
        print(
            "Synchronized "
            f"{result['documents_synced']} synthetic knowledge documents "
            f"({result['chunks_synced']} chunks)."
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    run_seed()
