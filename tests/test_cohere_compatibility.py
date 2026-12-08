from types import SimpleNamespace

from pkg_cost_ai.ai.ingestion import OpenAICompatibleEmbeddingClient
from pkg_cost_ai.ai.llm_client import OpenAICompatibleClient
from pkg_cost_ai.core.config import AISettings


def _cohere_settings() -> AISettings:
    return AISettings(
        base_url="https://api.cohere.ai/compatibility/v1",
        api_key="synthetic-key",
        model="command-a-plus-05-2026",
        timeout_seconds=10,
        embedding_model="embed-v4.0",
        embedding_dim=1536,
    )


def test_cohere_chat_uses_compatibility_supported_request_fields():
    captured_request = {}

    def create(**request):
        captured_request.update(request)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content="{}", tool_calls=None)
                )
            ],
            usage=None,
        )

    client = OpenAICompatibleClient(_cohere_settings())
    client._client = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(create=create),
        )
    )
    client.complete(
        messages=[{"role": "user", "content": "Return JSON."}],
        tools=[{"type": "function", "function": {"name": "lookup"}}],
        response_schema={"type": "object"},
    )

    assert captured_request["model"] == "command-a-plus-05-2026"
    assert captured_request["tools"]
    assert captured_request["response_format"] == {"type": "json_object"}
    assert "tool_choice" not in captured_request
    assert "parallel_tool_calls" not in captured_request
    assert "store" not in captured_request


def test_cohere_embeddings_omit_unsupported_dimensions_parameter():
    captured_request = {}

    def create(**request):
        captured_request.update(request)
        return SimpleNamespace(
            data=[SimpleNamespace(index=0, embedding=[0.1] * 1536)],
            usage=SimpleNamespace(prompt_tokens=1),
        )

    client = OpenAICompatibleEmbeddingClient(_cohere_settings())
    client._client = SimpleNamespace(
        embeddings=SimpleNamespace(create=create),
    )

    vectors = client.embed_texts(["synthetic text"])

    assert len(vectors) == 1
    assert len(vectors[0]) == 1536
    assert captured_request == {
        "model": "embed-v4.0",
        "input": ["synthetic text"],
        "encoding_format": "float",
    }
