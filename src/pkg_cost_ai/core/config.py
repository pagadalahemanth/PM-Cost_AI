"""Application configuration loaded from the process environment or .env."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv
from sqlalchemy.engine import URL


class AIConfigurationError(ValueError):
    """Raised when an AI request cannot be configured."""


class DatabaseConfigurationError(ValueError):
    """Raised when required local database configuration is invalid."""


@dataclass(frozen=True)
class AISettings:
    """Optional settings for an OpenAI-compatible language model."""

    base_url: str
    api_key: str | None
    model: str
    timeout_seconds: int
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 1536


def get_ai_settings() -> AISettings:
    """Load optional AI configuration without requiring an API key."""
    load_dotenv()
    base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").strip()
    model = os.getenv("LLM_MODEL", "gpt-4o-mini").strip()
    api_key = os.getenv("LLM_API_KEY", "").strip() or None
    timeout_value = os.getenv("LLM_TIMEOUT_SECONDS", "30")
    embedding_model = os.getenv(
        "EMBEDDING_MODEL",
        "text-embedding-3-small",
    ).strip()
    embedding_dim_value = os.getenv("EMBEDDING_DIM", "1536")

    if not base_url:
        raise AIConfigurationError("LLM_BASE_URL must not be empty.")
    if not model:
        raise AIConfigurationError("LLM_MODEL must not be empty.")
    try:
        timeout_seconds = int(timeout_value)
    except ValueError as error:
        raise AIConfigurationError(
            "LLM_TIMEOUT_SECONDS must be a positive integer."
        ) from error
    if timeout_seconds <= 0:
        raise AIConfigurationError(
            "LLM_TIMEOUT_SECONDS must be a positive integer."
        )
    if not embedding_model:
        raise AIConfigurationError("EMBEDDING_MODEL must not be empty.")
    try:
        embedding_dim = int(embedding_dim_value)
    except ValueError as error:
        raise AIConfigurationError(
            "EMBEDDING_DIM must be a positive integer."
        ) from error
    if embedding_dim <= 0:
        raise AIConfigurationError("EMBEDDING_DIM must be a positive integer.")

    return AISettings(
        base_url=base_url,
        api_key=api_key,
        model=model,
        timeout_seconds=timeout_seconds,
        embedding_model=embedding_model,
        embedding_dim=embedding_dim,
    )


def get_database_url() -> URL:
    """Build a SQLAlchemy URL without exposing credentials in a string."""
    load_dotenv()

    required_names = (
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "POSTGRES_PORT",
    )
    missing = []
    for name in required_names:
        value = os.getenv(name)
        if value is None or not value.strip():
            missing.append(name)
    if missing:
        raise DatabaseConfigurationError(
            "Missing required database settings: " + ", ".join(missing)
        )

    database = os.environ["POSTGRES_DB"]
    username = os.environ["POSTGRES_USER"]
    password = os.environ["POSTGRES_PASSWORD"]
    port_value = os.environ["POSTGRES_PORT"]

    try:
        port = int(port_value)
    except ValueError as error:
        raise DatabaseConfigurationError(
            "POSTGRES_PORT must be an integer between 1 and 65535."
        ) from error
    if not 1 <= port <= 65535:
        raise DatabaseConfigurationError(
            "POSTGRES_PORT must be an integer between 1 and 65535."
        )

    return URL.create(
        drivername="postgresql+psycopg",
        username=username,
        password=password,
        host="localhost",
        port=port,
        database=database,
    )
