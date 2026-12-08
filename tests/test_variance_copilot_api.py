import json
from contextlib import nullcontext
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from pkg_cost_ai.ai.llm_client import (
    LLMMessageResponse,
    OpenAICompatibleClient,
    ToolCallRequest,
)
from pkg_cost_ai.ai.tools import VarianceToolSuite
from pkg_cost_ai.ai.variance_copilot import VarianceCopilot
from pkg_cost_ai.api.app import create_app
from pkg_cost_ai.api.dependencies import (
    get_variance_copilot,
    get_variance_service,
)
from pkg_cost_ai.core.config import AIConfigurationError, AISettings
from pkg_cost_ai.domain.variance import (
    VarianceComparisonResult,
    VarianceDriver,
)


def comparison_payload() -> dict:
    return {
        "mapping_id": 42,
        "mapping_code": "MAP-SYN-001",
        "packaging_material_code": "PKG-SYN-001",
        "baseline_calculation_id": 101,
        "current_calculation_id": 102,
        "baseline_date": "2026-02-15",
        "current_date": "2026-03-15",
        "currency": "INR",
        "previous_total_cost": "100.000000",
        "current_total_cost": "106.000000",
        "absolute_delta": "6.000000",
        "percentage_delta": "6.00",
        "threshold_pct": "5.00",
        "breached_threshold": True,
        "recipe_version_changed": True,
        "cost_structure_version_changed": True,
        "drivers": [
            {
                "driver_key": "RAW_MATERIAL:RM-SYN-001",
                "component_type": "RAW_MATERIAL",
                "label": "RM-SYN-001",
                "previous_amount": "50.000000",
                "current_amount": "56.000000",
                "amount_delta": "6.000000",
                "percentage_delta": "12.00",
                "price_effect": "5.000000",
                "quantity_effect": "1.000000",
                "evidence": {
                    "previous_price_id": 10,
                    "current_price_id": 11,
                    "previous_recipe_component_id": 20,
                    "current_recipe_component_id": 21,
                },
            }
        ],
    }


def comparison_result() -> VarianceComparisonResult:
    driver = comparison_payload()["drivers"][0]
    return VarianceComparisonResult(
        mapping_id=42,
        mapping_code="MAP-SYN-001",
        packaging_material_code="PKG-SYN-001",
        baseline_calculation_id=101,
        current_calculation_id=102,
        baseline_date=date(2026, 2, 15),
        current_date=date(2026, 3, 15),
        currency="INR",
        previous_total_cost=Decimal("100.000000"),
        current_total_cost=Decimal("106.000000"),
        absolute_delta=Decimal("6.000000"),
        percentage_delta=Decimal("6.00"),
        threshold_pct=Decimal("5.00"),
        breached_threshold=True,
        recipe_version_changed=True,
        cost_structure_version_changed=True,
        drivers=(
            VarianceDriver(
                driver_key=driver["driver_key"],
                component_type=driver["component_type"],
                label=driver["label"],
                previous_amount=Decimal(driver["previous_amount"]),
                current_amount=Decimal(driver["current_amount"]),
                amount_delta=Decimal(driver["amount_delta"]),
                percentage_delta=Decimal(driver["percentage_delta"]),
                price_effect=Decimal(driver["price_effect"]),
                quantity_effect=Decimal(driver["quantity_effect"]),
                evidence=driver["evidence"],
            ),
        ),
    )


class FakeToolSuite:
    def get_tool_definitions(self) -> list[dict]:
        return []

    def execute(self, tool_name: str, arguments_json: str) -> str:
        if tool_name == "list_packaging_mappings":
            return json.dumps(
                [{"mapping_id": 42, "mapping_code": "MAP-SYN-001"}]
            )
        if tool_name == "compare_mapping_variance":
            return json.dumps(comparison_payload())
        return json.dumps({"error": "Unsupported fake tool."})


class FakeLLMClient:
    def __init__(self, responses: list[LLMMessageResponse]) -> None:
        self.responses = responses
        self.calls: list[dict] = []

    def complete(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        response_schema: dict | None = None,
    ) -> LLMMessageResponse:
        self.calls.append(
            {
                "messages": messages,
                "tools": tools,
                "response_schema": response_schema,
            }
        )
        return self.responses.pop(0)


def valid_explanation_json() -> str:
    return json.dumps(
        {
            "summary": "The stored calculations show a cost increase.",
            "mapping_code": "MODEL-MUST-NOT-OVERRIDE",
            "packaging_material_code": "MODEL-MUST-NOT-OVERRIDE",
            "baseline_date": "1900-01-01",
            "current_date": "1900-01-02",
            "previous_total_cost": "1",
            "current_total_cost": "2",
            "absolute_delta": "1",
            "percentage_delta": "100",
            "threshold_breached": False,
            "recommended_approval_action": "AUTO_APPROVE_ELIGIBLE",
            "key_drivers": [],
            "governance_notes": ["Use configured approval policy."],
            "tool_calls_made": [],
            "data_gaps": [],
        }
    )


def make_tool_response(call_id: str, name: str, args: dict) -> LLMMessageResponse:
    return LLMMessageResponse(
        content=None,
        tool_calls=(
            ToolCallRequest(
                id=call_id,
                name=name,
                arguments_json=json.dumps(args),
            ),
        ),
        prompt_tokens=4,
        completion_tokens=2,
    )


def make_copilot() -> tuple[VarianceCopilot, FakeLLMClient]:
    llm_client = FakeLLMClient(
        [
            make_tool_response(
                "call-1",
                "list_packaging_mappings",
                {"packaging_material_code": "PKG-SYN-001"},
            ),
            make_tool_response(
                "call-2",
                "compare_mapping_variance",
                {
                    "mapping_id": 42,
                    "baseline_date": "2026-02-15",
                    "current_date": "2026-03-15",
                },
            ),
            LLMMessageResponse("The comparison is ready.", (), 4, 2),
            LLMMessageResponse(valid_explanation_json(), (), 4, 2),
        ]
    )
    return VarianceCopilot(llm_client, FakeToolSuite()), llm_client


def test_copilot_runs_multiple_tools_and_grounds_final_citations():
    copilot, llm_client = make_copilot()

    result = copilot.explain(
        "Why did PKG-SYN-001 cost change?",
        date(2026, 2, 15),
        date(2026, 3, 15),
    )

    assert result.iterations == 4
    assert result.prompt_tokens == 16
    assert result.completion_tokens == 8
    assert llm_client.calls[-1]["tools"] is None
    assert llm_client.calls[-1]["response_schema"] is not None
    explanation = result.explanation
    assert explanation.mapping_code == "MAP-SYN-001"
    assert explanation.packaging_material_code == "PKG-SYN-001"
    assert explanation.absolute_delta == "6.000000"
    assert explanation.percentage_delta == "6.00"
    assert explanation.threshold_breached
    assert explanation.recommended_approval_action == "L1_L2_REVIEW_REQUIRED"
    assert explanation.tool_calls_made == [
        "list_packaging_mappings",
        "compare_mapping_variance",
    ]
    assert explanation.key_drivers[0].evidence_source == (
        "raw_material_price#10 -> raw_material_price#11; "
        "recipe_component#20 -> recipe_component#21"
    )


def test_copilot_enforces_maximum_tool_iterations():
    repeated = make_tool_response(
        "call-loop",
        "list_packaging_mappings",
        {},
    )
    llm_client = FakeLLMClient([repeated, repeated])
    copilot = VarianceCopilot(llm_client, FakeToolSuite(), max_iterations=2)

    with pytest.raises(RuntimeError, match="max_iterations=2"):
        copilot.explain("Check the mapping list.")


def test_copilot_retries_one_invalid_final_json_response():
    llm_client = FakeLLMClient(
        [
            make_tool_response(
                "compare",
                "compare_mapping_variance",
                {
                    "mapping_id": 42,
                    "baseline_date": "2026-02-15",
                    "current_date": "2026-03-15",
                },
            ),
            LLMMessageResponse("The comparison is ready.", (), 1, 1),
            LLMMessageResponse("{invalid json", (), 1, 1),
            LLMMessageResponse(valid_explanation_json(), (), 1, 1),
        ]
    )
    copilot = VarianceCopilot(llm_client, FakeToolSuite())

    result = copilot.explain("Explain the stored variance.")

    assert result.iterations == 4
    assert result.explanation.absolute_delta == "6.000000"
    assert "Correct the previous response." in (
        llm_client.calls[-1]["messages"][-1]["content"]
    )


def test_unknown_tool_is_rejected_without_database_access():
    tool_suite = VarianceToolSuite(sessionmaker())
    result = json.loads(tool_suite.execute("unlisted_tool", "{}"))

    assert "allowlisted" in result["error"]


def test_missing_api_key_is_reported_as_service_unavailable():
    app = create_app()

    class MissingKeyCopilot:
        def explain(self, question, baseline_date, current_date):
            raise AIConfigurationError("LLM_API_KEY is required.")

    app.dependency_overrides[get_variance_copilot] = MissingKeyCopilot
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/ai/explain-variance",
            json={"question": "Explain a variance."},
        )
    app.dependency_overrides.clear()

    assert response.status_code == 503
    assert response.json()["detail"] == "LLM_API_KEY is required."


def test_missing_api_key_is_checked_only_when_requesting_llm_completion():
    client = OpenAICompatibleClient(
        AISettings(
            base_url="https://api.openai.com/v1",
            api_key=None,
            model="gpt-4o-mini",
            timeout_seconds=30,
        )
    )

    with pytest.raises(AIConfigurationError, match="LLM_API_KEY"):
        client.complete(messages=[])


def test_api_serves_ai_explanation_and_variance_endpoints_without_live_llm():
    app = create_app()
    copilot, _ = make_copilot()

    class FakeVarianceService:
        def compare_for_mapping(
            self,
            mapping_id: int,
            baseline_date: date,
            current_date: date,
            threshold_pct: Decimal,
        ) -> VarianceComparisonResult:
            return comparison_result()

        def scan_threshold_breaches(
            self,
            baseline_date: date,
            current_date: date,
            threshold_pct: Decimal,
        ) -> list[VarianceComparisonResult]:
            return [comparison_result()]

    app.dependency_overrides[get_variance_copilot] = lambda: copilot
    app.dependency_overrides[get_variance_service] = FakeVarianceService
    with TestClient(app) as client:
        ai_response = client.post(
            "/api/v1/ai/explain-variance",
            json={
                "question": "Why did PKG-SYN-001 cost change?",
                "baseline_date": "2026-02-15",
                "current_date": "2026-03-15",
            },
        )
        compare_response = client.get(
            "/api/v1/variances/compare",
            params={
                "mapping_id": 42,
                "baseline_date": "2026-02-15",
                "current_date": "2026-03-15",
            },
        )
        breach_response = client.get(
            "/api/v1/variances/breaches",
            params={
                "baseline_date": "2026-02-15",
                "current_date": "2026-03-15",
            },
        )

    app.dependency_overrides.clear()
    assert ai_response.status_code == 200
    ai_body = ai_response.json()
    assert ai_body["explanation"]["key_drivers"][0]["evidence_source"]
    assert ai_body["iterations"] == 4
    assert compare_response.status_code == 200
    assert compare_response.json()["absolute_delta"] == "6.000000"
    assert breach_response.status_code == 200
    assert len(breach_response.json()["comparisons"]) == 1


def test_health_endpoint_uses_database_dependency():
    app = create_app()

    class FakeSession:
        def execute(self, statement):
            assert str(statement) == "SELECT 1"

    class FakeSessionFactory:
        def begin(self):
            return nullcontext(FakeSession())

    from pkg_cost_ai.api.dependencies import get_session_factory

    app.dependency_overrides[get_session_factory] = FakeSessionFactory
    with TestClient(app) as client:
        response = client.get("/health")
    app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "connected"}
