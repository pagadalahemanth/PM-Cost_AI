"""OpenAI-compatible chat-completion client and protocol."""

from dataclasses import dataclass
from time import perf_counter
from typing import Any, Protocol
from urllib.parse import urlsplit

from openai import OpenAI

from pkg_cost_ai.core.config import AIConfigurationError, AISettings
from pkg_cost_ai.core.telemetry import (
    record_ai_call_started,
    record_ai_latency,
    record_ai_usage,
)


def is_cohere_compatibility_endpoint(base_url: str) -> bool:
    parsed_url = urlsplit(base_url)
    return (
        parsed_url.hostname in {"api.cohere.ai", "api.cohere.com"}
        and parsed_url.path.rstrip("/").startswith("/compatibility/")
    )


@dataclass(frozen=True)
class ToolCallRequest:
    id: str
    name: str
    arguments_json: str


@dataclass(frozen=True)
class LLMMessageResponse:
    content: str | None
    tool_calls: tuple[ToolCallRequest, ...]
    prompt_tokens: int = 0
    completion_tokens: int = 0


class LLMClient(Protocol):
    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> LLMMessageResponse: ...


class OpenAICompatibleClient:
    """Call an OpenAI-compatible chat-completions endpoint on demand."""

    def __init__(self, settings: AISettings) -> None:
        self._settings = settings
        self._client: OpenAI | None = None

    def _get_client(self) -> OpenAI:
        if not self._settings.api_key:
            raise AIConfigurationError(
                "LLM_API_KEY is required to make a live AI request."
            )
        if self._client is None:
            self._client = OpenAI(
                base_url=self._settings.base_url,
                api_key=self._settings.api_key,
                timeout=self._settings.timeout_seconds,
            )
        return self._client

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        response_schema: dict[str, Any] | None = None,
    ) -> LLMMessageResponse:
        started_at = perf_counter()
        record_ai_call_started(self._settings.model)
        try:
            client = self._get_client()
            request: dict[str, Any] = {
                "model": self._settings.model,
                "messages": messages,
            }
            if tools is not None:
                request["tools"] = tools
                if not is_cohere_compatibility_endpoint(
                    self._settings.base_url
                ):
                    request["tool_choice"] = "auto"
            if response_schema is not None:
                request["response_format"] = {"type": "json_object"}

            response = client.chat.completions.create(**request)
            message = response.choices[0].message
            usage = response.usage
            prompt_tokens = usage.prompt_tokens if usage is not None else 0
            completion_tokens = (
                usage.completion_tokens if usage is not None else 0
            )
            record_ai_usage(
                self._settings.model,
                prompt_tokens,
                completion_tokens,
            )
            return LLMMessageResponse(
                content=message.content,
                tool_calls=tuple(
                    ToolCallRequest(
                        id=tool_call.id,
                        name=tool_call.function.name,
                        arguments_json=tool_call.function.arguments,
                    )
                    for tool_call in (message.tool_calls or [])
                ),
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
            )
        finally:
            record_ai_latency((perf_counter() - started_at) * 1000)
