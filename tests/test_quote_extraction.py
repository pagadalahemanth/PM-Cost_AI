from datetime import date

import pytest
from pydantic import ValidationError

from pkg_cost_ai.ai.ingestion import (
    AIResponseError,
    ExtractedQuoteLine,
    QuoteExtractor,
    QuoteExtractionResponse,
)
from pkg_cost_ai.ai.llm_client import LLMMessageResponse


def response(content: str) -> LLMMessageResponse:
    return LLMMessageResponse(content=content, tool_calls=())


class FakeLLMClient:
    def __init__(self, responses: list[LLMMessageResponse]) -> None:
        self.responses = responses
        self.calls: list[dict] = []

    def complete(self, messages, tools=None, response_schema=None):
        self.calls.append(
            {
                "messages": messages,
                "tools": tools,
                "response_schema": response_schema,
            }
        )
        return self.responses.pop(0)


VALID_LINE = (
    '{"lines":[{"line_number":1,"material_text":"RM-SYN-001 resin",'
    '"supplier_text":"SUP-SYN-001","site_text":null,"unit_price":"12.3400",'
    '"currency":"INR","unit_of_measure":"KG",'
    '"effective_from":"2026-01-01","effective_to":null}]}'
)


def test_extractor_validates_quote_line_schema_and_required_dates():
    client = FakeLLMClient([response(VALID_LINE)])

    lines = QuoteExtractor(client).extract("Synthetic quote text")

    assert len(lines) == 1
    assert lines[0].material_text == "RM-SYN-001 resin"
    assert lines[0].effective_from == date(2026, 1, 1)
    assert client.calls[0]["response_schema"] is not None


def test_extractor_repairs_invalid_json_once():
    client = FakeLLMClient(
        [
            response('{"lines":[{"line_number":1,"unit_price":"invalid"}]}'),
            response(VALID_LINE),
        ]
    )

    lines = QuoteExtractor(client).extract("Synthetic quote text")

    assert lines[0].currency == "INR"
    assert len(client.calls) == 2
    assert "Validation errors" in client.calls[1]["messages"][-1]["content"]


def test_extractor_surfaces_invalid_second_attempt_without_returning_fallback():
    client = FakeLLMClient([response("{}"), response("{}")])

    with pytest.raises(AIResponseError, match="one repair attempt"):
        QuoteExtractor(client).extract("Synthetic quote text")

    assert len(client.calls) == 2


@pytest.mark.parametrize(
    "values",
    [
        {
            "line_number": 1,
            "material_text": "material",
            "supplier_text": "supplier",
            "unit_price": "1.0000",
            "currency": "inr",
            "unit_of_measure": "KG",
            "effective_from": "2026-01-01",
            "effective_to": "2026-01-01",
        },
        {
            "line_number": 1,
            "material_text": "material",
            "supplier_text": "supplier",
            "unit_price": "0",
            "currency": "INR",
            "unit_of_measure": "KG",
            "effective_from": "2026-01-01",
        },
    ],
)
def test_quote_line_rejects_invalid_price_currency_or_interval(values):
    with pytest.raises(ValidationError):
        ExtractedQuoteLine.model_validate(values)


def test_quote_response_rejects_duplicate_line_numbers():
    line = {
        "line_number": 1,
        "material_text": "material",
        "supplier_text": "supplier",
        "unit_price": "1.0000",
        "currency": "INR",
        "unit_of_measure": "KG",
        "effective_from": "2026-01-01",
    }

    with pytest.raises(ValidationError, match="unique"):
        QuoteExtractionResponse.model_validate({"lines": [line, line]})
