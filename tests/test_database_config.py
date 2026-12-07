import pytest

from pkg_cost_ai.core import config
from pkg_cost_ai.core.config import (
    DatabaseConfigurationError,
    get_database_url,
)


def test_database_url_uses_psycopg_and_encapsulates_credentials(monkeypatch):
    monkeypatch.setattr(config, "load_dotenv", lambda: None)
    monkeypatch.setenv("POSTGRES_DB", "pkg_cost_ai")
    monkeypatch.setenv("POSTGRES_USER", "pkg_cost_dev")
    monkeypatch.setenv("POSTGRES_PASSWORD", "test:/@value")
    monkeypatch.setenv("POSTGRES_PORT", "5432")

    url = get_database_url()

    assert url.drivername == "postgresql+psycopg"
    assert url.host == "localhost"
    assert url.port == 5432
    assert url.database == "pkg_cost_ai"
    assert url.username == "pkg_cost_dev"
    assert url.password == "test:/@value"
    assert "test:/@value" not in url.render_as_string(hide_password=True)


def test_database_url_reports_missing_settings(monkeypatch):
    monkeypatch.setattr(config, "load_dotenv", lambda: None)
    for name in (
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "POSTGRES_PORT",
    ):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(DatabaseConfigurationError, match="POSTGRES_DB"):
        get_database_url()


@pytest.mark.parametrize("port", ["zero", "0", "65536"])
def test_database_url_rejects_invalid_port(monkeypatch, port):
    monkeypatch.setattr(config, "load_dotenv", lambda: None)
    monkeypatch.setenv("POSTGRES_DB", "pkg_cost_ai")
    monkeypatch.setenv("POSTGRES_USER", "pkg_cost_dev")
    monkeypatch.setenv("POSTGRES_PASSWORD", "local-test-password")
    monkeypatch.setenv("POSTGRES_PORT", port)

    with pytest.raises(DatabaseConfigurationError, match="POSTGRES_PORT"):
        get_database_url()
