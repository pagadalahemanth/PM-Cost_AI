"""Synchronous SQLAlchemy engine and session-factory helpers."""

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, URL
from sqlalchemy.orm import Session, sessionmaker

from pkg_cost_ai.core.config import get_database_url


def create_database_engine(database_url: URL | None = None) -> Engine:
    """Create an engine without opening a connection during module import."""
    url = database_url if database_url is not None else get_database_url()
    return create_engine(url, pool_pre_ping=True)


def create_session_factory(
    engine: Engine | None = None,
) -> sessionmaker[Session]:
    """Create a reusable session factory, using a local engine by default."""
    bound_engine = engine if engine is not None else create_database_engine()
    return sessionmaker(
        bind=bound_engine,
        class_=Session,
        autoflush=False,
        expire_on_commit=False,
    )
