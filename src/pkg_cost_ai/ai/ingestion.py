"""Embedding and structured quote-extraction clients."""

import json
import math
from datetime import date
from decimal import Decimal
from time import perf_counter
from typing import Protocol

from openai import OpenAI
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from pkg_cost_ai.ai.llm_client import (
    LLMClient,
    is_cohere_compatibility_endpoint,
)
from pkg_cost_ai.core.config import AIConfigurationError, AISettings
from pkg_cost_ai.core.telemetry import (
    record_ai_call_started,
    record_ai_latency,
    record_ai_usage,
)

MAX_QUOTE_LINES = 200


class AIResponseError(RuntimeError):
    """Raised when an AI provider returns unusable structured data."""


class EmbeddingClient(Protocol):
    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


class OpenAICompatibleEmbeddingClient:
    """Request embeddings using the configured OpenAI-compatible endpoint."""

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

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if any(not text.strip() for text in texts):
            raise ValueError("Embedding inputs must not be blank.")

        started_at = perf_counter()
        record_ai_call_started(
            self._settings.embedding_model,
            count_iteration=False,
        )
        try:
            if is_cohere_compatibility_endpoint(self._settings.base_url):
                response = self._get_client().embeddings.create(
                    model=self._settings.embedding_model,
                    input=texts,
                    encoding_format="float",
                )
            else:
                response = self._get_client().embeddings.create(
                    model=self._settings.embedding_model,
                    input=texts,
                    dimensions=self._settings.embedding_dim,
                )
            ordered_data = sorted(response.data, key=lambda item: item.index)
            if [item.index for item in ordered_data] != list(range(len(texts))):
                raise AIResponseError(
                    "The embedding provider returned unexpected vector indices."
                )

            vectors: list[list[float]] = []
            for item in ordered_data:
                vector = [float(value) for value in item.embedding]
                if len(vector) != self._settings.embedding_dim:
                    raise AIResponseError(
                        "The embedding provider returned a vector with an "
                        "unexpected dimension."
                    )
                if any(not math.isfinite(value) for value in vector):
                    raise AIResponseError(
                        "The embedding provider returned a non-finite vector value."
                    )
                vectors.append(vector)
            prompt_tokens = (
                response.usage.prompt_tokens
                if response.usage is not None
                else 0
            )
            record_ai_usage(self._settings.embedding_model, prompt_tokens, 0)
            return vectors
        finally:
            record_ai_latency((perf_counter() - started_at) * 1000)


class ExtractedQuoteLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    line_number: int = Field(gt=0)
    material_text: str = Field(min_length=1, max_length=200)
    supplier_text: str = Field(min_length=1, max_length=160)
    site_text: str | None = Field(default=None, max_length=160)
    unit_price: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    unit_of_measure: str = Field(min_length=1, max_length=16)
    effective_from: date
    effective_to: date | None = None

    @field_validator(
        "material_text",
        "supplier_text",
        "site_text",
        "unit_of_measure",
        mode="before",
    )
    @classmethod
    def strip_nonblank_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Text fields must be strings.")
        normalized = value.strip()
        if not normalized:
            raise ValueError("Text fields must not be blank.")
        return normalized

    @field_validator("unit_price")
    @classmethod
    def require_finite_price(cls, value: Decimal) -> Decimal:
        if not value.is_finite():
            raise ValueError("unit_price must be finite.")
        return value

    @model_validator(mode="after")
    def validate_effective_dates(self) -> ExtractedQuoteLine:
        if self.effective_to is not None and self.effective_to <= self.effective_from:
            raise ValueError("effective_to must be later than effective_from.")
        return self


class QuoteExtractionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lines: list[ExtractedQuoteLine] = Field(
        min_length=1,
        max_length=MAX_QUOTE_LINES,
    )

    @model_validator(mode="after")
    def require_unique_line_numbers(self) -> QuoteExtractionResponse:
        line_numbers = [line.line_number for line in self.lines]
        if len(line_numbers) != len(set(line_numbers)):
            raise ValueError("line_number values must be unique.")
        return self


_EXTRACTION_SCHEMA = QuoteExtractionResponse.model_json_schema()
_SYSTEM_PROMPT = f"""\
Extract supplier quote lines as one JSON object with a "lines" array matching the
provided schema. Do not infer missing prices, currencies, units, suppliers, or
effective dates. A missing required value makes the response invalid. Use null
for a site only when the quote does not specify one. Return only the JSON object.
Required response schema: {json.dumps(_EXTRACTION_SCHEMA, separators=(",", ":"))}
"""


class QuoteExtractor:
    """Extract quote lines and make one structured-output repair attempt."""

    def __init__(self, llm_client: LLMClient) -> None:
        self._llm_client = llm_client

    def extract(self, raw_text: str) -> list[ExtractedQuoteLine]:
        if not raw_text.strip():
            raise ValueError("Quote text must not be blank.")

        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": raw_text},
        ]
        response = self._llm_client.complete(
            messages=messages,
            response_schema=_EXTRACTION_SCHEMA,
        )
        try:
            return QuoteExtractionResponse.model_validate_json(
                response.content or ""
            ).lines
        except ValidationError as first_error:
            messages.extend(
                [
                    {"role": "assistant", "content": response.content or ""},
                    {
                        "role": "user",
                        "content": (
                            "Repair the JSON response to match the supplied schema. "
                            "Do not invent missing quote values. Validation errors: "
                            f"{first_error}"
                        ),
                    },
                ]
            )
        repaired = self._llm_client.complete(
            messages=messages,
            response_schema=_EXTRACTION_SCHEMA,
        )
        try:
            return QuoteExtractionResponse.model_validate_json(
                repaired.content or ""
            ).lines
        except ValidationError as error:
            raise AIResponseError(
                "The quote extractor did not return valid quote-line data after "
                "one repair attempt."
            ) from error
