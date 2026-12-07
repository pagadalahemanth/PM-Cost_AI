"""Application configuration loaded from the process environment or .env."""

import os

from dotenv import load_dotenv
from sqlalchemy.engine import URL


class DatabaseConfigurationError(ValueError):
    """Raised when required local database configuration is invalid."""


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
