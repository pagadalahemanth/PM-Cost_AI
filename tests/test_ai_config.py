import pytest

from pkg_cost_ai.core import config
from pkg_cost_ai.core.config import AIConfigurationError, get_ai_settings


def test_ai_settings_do_not_require_an_api_key(monkeypatch):
    monkeypatch.setattr(config, "load_dotenv", lambda: None)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("EMBEDDING_MODEL", raising=False)
    monkeypatch.delenv("EMBEDDING_DIM", raising=False)

    settings = get_ai_settings()

    assert settings.api_key is None
    assert settings.base_url == "https://api.openai.com/v1"
    assert settings.model == "gpt-4o-mini"
    assert settings.timeout_seconds == 30
    assert settings.embedding_model == "text-embedding-3-small"
    assert settings.embedding_dim == 1536


@pytest.mark.parametrize("timeout", ["not-a-number", "0", "-1"])
def test_ai_settings_reject_invalid_timeout(monkeypatch, timeout):
    monkeypatch.setattr(config, "load_dotenv", lambda: None)
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", timeout)

    with pytest.raises(AIConfigurationError, match="positive integer"):
        get_ai_settings()


@pytest.mark.parametrize("dimension", ["not-a-number", "0", "-1"])
def test_ai_settings_reject_invalid_embedding_dimension(monkeypatch, dimension):
    monkeypatch.setattr(config, "load_dotenv", lambda: None)
    monkeypatch.setenv("EMBEDDING_DIM", dimension)

    with pytest.raises(AIConfigurationError, match="positive integer"):
        get_ai_settings()
