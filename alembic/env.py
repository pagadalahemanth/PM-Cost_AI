"""Alembic migration environment for the local PostgreSQL database."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from pkg_cost_ai.core.config import get_database_url
from pkg_cost_ai.infrastructure.database.base import Base
from pkg_cost_ai.infrastructure.database.models import (
    BusinessUnit,
    CatalogEmbedding,
    CostCalculation,
    CostCalculationLine,
    CostStructure,
    CostStructureComponent,
    CostStructureVersion,
    ChatMessage,
    ChatSession,
    AiExecutionLog,
    KnowledgeChunk,
    KnowledgeDocument,
    PackagingMaterial,
    PackagingCostMapping,
    RawMaterial,
    RawMaterialPrice,
    QuoteIngestionBatch,
    QuoteIngestionItem,
    Recipe,
    RecipeComponent,
    RecipeVersion,
    Site,
    Supplier,
)

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Importing each model above registers its table on the shared metadata.
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Render migrations using the configured URL without connecting."""
    database_url = get_database_url()
    context.configure(
        url=database_url.render_as_string(hide_password=False),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migration operations through a short-lived synchronous engine."""
    connectable = create_engine(
        get_database_url(),
        poolclass=pool.NullPool,
        pool_pre_ping=True,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            compare_server_default=True,
        )

        with context.begin_transaction():
            context.run_migrations()

    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
