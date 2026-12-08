from types import SimpleNamespace

import pytest

from pkg_cost_ai.ai.ingestion import (
    AIResponseError,
    OpenAICompatibleEmbeddingClient,
)
from pkg_cost_ai.core.config import AISettings


class FakeEmbeddingEndpoint:
    def __init__(self) -> None:
        self.request = None

    def create(self, **request):
        self.request = request
        return SimpleNamespace(
            data=[
                SimpleNamespace(index=1, embedding=[0.3, 0.4]),
                SimpleNamespace(index=0, embedding=[0.1, 0.2]),
            ],
            usage=SimpleNamespace(prompt_tokens=0),
        )


def settings() -> AISettings:
    return AISettings(
        base_url="https://example.invalid/v1",
        api_key="synthetic-key",
        model="synthetic-chat-model",
        timeout_seconds=10,
        embedding_model="synthetic-embedding-model",
        embedding_dim=2,
    )


def test_embedding_client_orders_vectors_by_provider_index_and_uses_dimension():
    endpoint = FakeEmbeddingEndpoint()
    client = OpenAICompatibleEmbeddingClient(settings())
    client._client = SimpleNamespace(embeddings=SimpleNamespace(create=endpoint.create))

    vectors = client.embed_texts(["first", "second"])

    assert vectors == [[0.1, 0.2], [0.3, 0.4]]
    assert endpoint.request == {
        "model": "synthetic-embedding-model",
        "input": ["first", "second"],
        "dimensions": 2,
    }


def test_embedding_client_rejects_missing_or_wrong_dimension_results():
    endpoint = FakeEmbeddingEndpoint()
    client = OpenAICompatibleEmbeddingClient(settings())
    client._client = SimpleNamespace(embeddings=SimpleNamespace(create=endpoint.create))
    client._settings = AISettings(
        base_url="https://example.invalid/v1",
        api_key="synthetic-key",
        model="synthetic-chat-model",
        timeout_seconds=10,
        embedding_model="synthetic-embedding-model",
        embedding_dim=3,
    )

    with pytest.raises(AIResponseError, match="unexpected dimension"):
        client.embed_texts(["first", "second"])


def test_embedding_client_does_not_call_provider_for_empty_input():
    client = OpenAICompatibleEmbeddingClient(settings())

    assert client.embed_texts([]) == []
