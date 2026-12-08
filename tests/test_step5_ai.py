import json
from contextlib import nullcontext
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient

from pkg_cost_ai.ai.llm_client import LLMMessageResponse, ToolCallRequest
from pkg_cost_ai.ai.monthly_digest import MonthlyDigestGenerator
from pkg_cost_ai.ai.schemas import CopilotChatResponse, MonthlyDigestResponse
from pkg_cost_ai.ai.unified_copilot import UnifiedCopilot
from pkg_cost_ai.ai.unified_tools import UnifiedCopilotToolSuite
from pkg_cost_ai.api.app import create_app
from pkg_cost_ai.api.dependencies import (
    get_knowledge_service,
    get_monthly_digest_generator,
    get_unified_copilot,
    get_what_if_service,
)
from pkg_cost_ai.domain.variance import VarianceComparisonResult


class FakeLLM:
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


class FakeKnowledgeService:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def search(self, query_text: str, top_k: int, category: str | None):
        self.calls.append(
            {"query_text": query_text, "top_k": top_k, "category": category}
        )
        return [
            {
                "doc_code": "SYN-GOVERNANCE",
                "title": "Synthetic governance",
                "category": "GOVERNANCE",
                "section_heading": "Approval limits",
                "chunk_text": "The review threshold is 5%.",
                "score": "0.9000",
            }
        ]


class FakeWhatIfService:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def simulate(self, effective_on, scenario, mapping_id=None):
        self.calls.append(
            {
                "effective_on": effective_on,
                "scenario": scenario,
                "mapping_id": mapping_id,
            }
        )
        return []


class FakeChatSessionFactory:
    def begin(self):
        return nullcontext(object())


class FakeChatRepository:
    def __init__(self) -> None:
        self.chat_session = None
        self.messages: list[object] = []

    def get_or_create_session(self, session_uuid):
        if self.chat_session is None:
            self.chat_session = SimpleNamespace(
                id=1,
                session_uuid=session_uuid or str(uuid4()),
                title="Costing Copilot Session",
                created_at=datetime.now(timezone.utc),
            )
        return self.chat_session

    def get_session_by_uuid(self, session_uuid):
        if (
            self.chat_session is not None
            and self.chat_session.session_uuid == session_uuid
        ):
            return self.chat_session
        return None

    def append_message(
        self,
        session_id,
        role,
        content,
        structured_payload=None,
        tool_calls_json=None,
    ):
        message = SimpleNamespace(
            id=len(self.messages) + 1,
            session_id=session_id,
            role=role,
            content=content,
            structured_payload=structured_payload,
            tool_calls_json=tool_calls_json,
            created_at=datetime.now(timezone.utc),
        )
        self.messages.append(message)
        return message

    def list_recent_messages(self, session_id, limit=10):
        return self.messages[-limit:]

    def list_messages(self, session_id):
        return list(self.messages)


def _tool_call(name: str, arguments: dict) -> LLMMessageResponse:
    return LLMMessageResponse(
        content=None,
        tool_calls=(
            ToolCallRequest(
                id="call-1",
                name=name,
                arguments_json=json.dumps(arguments),
            ),
        ),
        prompt_tokens=3,
        completion_tokens=1,
    )


def test_unified_tool_suite_has_seven_allowlisted_tools_and_validates_args():
    knowledge = FakeKnowledgeService()
    what_if = FakeWhatIfService()
    suite = UnifiedCopilotToolSuite(
        session_factory=None,
        knowledge_service=knowledge,
        what_if_service=what_if,
    )

    definitions = suite.get_tool_definitions()
    names = [definition["function"]["name"] for definition in definitions]
    search_result = json.loads(
        suite.execute(
            "search_costing_policies",
            json.dumps({"query": "approval", "category": "GOVERNANCE"}),
        )
    )
    invalid_result = json.loads(
        suite.execute(
            "search_costing_policies",
            json.dumps({"query": "approval", "top_k": 100}),
        )
    )
    simulation_result = json.loads(
        suite.execute(
            "run_what_if_simulation",
            json.dumps(
                {
                    "effective_on": "2026-03-15",
                    "raw_material_shocks": [
                        {"material_code": "RM-SYN-001", "pct_change": "10"}
                    ],
                    "mapping_id": 25,
                }
            ),
        )
    )
    unknown_result = json.loads(suite.execute("write_prices", "{}"))

    assert len(names) == len(set(names)) == 7
    assert search_result[0]["doc_code"] == "SYN-GOVERNANCE"
    assert knowledge.calls == [
        {
            "query_text": "approval",
            "top_k": 3,
            "category": "GOVERNANCE",
        }
    ]
    assert "error" in invalid_result
    assert simulation_result == []
    assert what_if.calls[0]["effective_on"] == date(2026, 3, 15)
    assert what_if.calls[0]["mapping_id"] == 25
    assert (
        what_if.calls[0]["scenario"].raw_material_shocks[0].pct_change
        == Decimal("10")
    )
    assert "allowlisted" in unknown_result["error"]


def test_unified_copilot_persists_chat_and_grounds_policy_citations():
    repo = FakeChatRepository()
    knowledge = FakeKnowledgeService()
    what_if = FakeWhatIfService()
    tool_suite = UnifiedCopilotToolSuite(
        session_factory=None,
        knowledge_service=knowledge,
        what_if_service=what_if,
    )
    draft = json.dumps(
        {
            "answer_markdown": "The synthetic policy sets a 5% review threshold.",
            "numeric_facts": ["5%", "999%"],
            "recommended_actions": ["Review the relevant policy section."],
            "variance_explanation": None,
        }
    )
    llm = FakeLLM(
        [
            _tool_call(
                "search_costing_policies",
                {"query": "approval threshold", "category": "GOVERNANCE"},
            ),
            LLMMessageResponse("Evidence retrieved.", (), 3, 1),
            LLMMessageResponse(draft, (), 3, 1),
        ]
    )
    copilot = UnifiedCopilot(
        session_factory=FakeChatSessionFactory(),
        llm_client=llm,
        tool_suite=tool_suite,
        chat_repository_factory=lambda session: repo,
    )

    response = copilot.chat(
        "What is the review threshold?",
        session_uuid="12345678-1234-5678-1234-567812345678",
    )
    history = copilot.get_history(response.session_uuid)

    assert response.policy_citations[0].doc_code == "SYN-GOVERNANCE"
    assert response.numeric_facts == ["5%"]
    assert response.intents_used == ["search_costing_policies"]
    assert llm.calls[-1]["response_schema"] is not None
    assert len(history["messages"]) == 2
    assert history["messages"][-1]["structured_payload"]["session_uuid"] == (
        "12345678-1234-5678-1234-567812345678"
    )
    assert history["messages"][-1]["tool_calls_json"][0]["name"] == (
        "search_costing_policies"
    )


def _comparison() -> VarianceComparisonResult:
    return VarianceComparisonResult(
        mapping_id=7,
        mapping_code="MAP-SYN-007",
        packaging_material_code="PKG-SYN-007",
        baseline_calculation_id=20,
        current_calculation_id=21,
        baseline_date=date(2026, 2, 1),
        current_date=date(2026, 3, 1),
        currency="INR",
        previous_total_cost=Decimal("100.000000"),
        current_total_cost=Decimal("108.000000"),
        absolute_delta=Decimal("8.000000"),
        percentage_delta=Decimal("8.00"),
        threshold_pct=Decimal("5.00"),
        breached_threshold=True,
        recipe_version_changed=False,
        cost_structure_version_changed=False,
        drivers=(),
    )


class FakeVarianceService:
    def scan_threshold_breaches(self, baseline_date, current_date, threshold_pct):
        return [_comparison()]


def test_monthly_digest_overrides_dates_counts_and_breach_facts():
    llm = FakeLLM(
        [
            LLMMessageResponse(
                json.dumps(
                    {
                        "baseline_date": "1900-01-01",
                        "current_date": "1900-01-02",
                        "threshold_pct": "999",
                        "executive_summary": "One mapping needs review.",
                        "breached_count": 999,
                        "top_breaches": [],
                        "negotiation_talking_points": ["Request a price breakdown."],
                        "governance_reminders": ["Follow approval limits."],
                    }
                ),
                (),
                5,
                3,
            )
        ]
    )
    digest = MonthlyDigestGenerator(
        llm_client=llm,
        variance_service=FakeVarianceService(),
        knowledge_service=FakeKnowledgeService(),
    ).generate(
        baseline_date=date(2026, 2, 1),
        current_date=date(2026, 3, 1),
        threshold_pct=Decimal("5.00"),
    )

    assert digest.baseline_date == "2026-02-01"
    assert digest.current_date == "2026-03-01"
    assert digest.breached_count == 1
    assert digest.top_breaches[0].mapping_code == "MAP-SYN-007"
    assert digest.top_breaches[0].percentage_delta == "8.00"
    assert "MAP-SYN-007" in llm.calls[0]["messages"][1]["content"]


def test_what_if_route_returns_read_only_simulation_envelope():
    app = create_app()
    service = FakeWhatIfService()
    app.dependency_overrides[get_what_if_service] = lambda: service
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/what-if/simulations",
            json={"effective_on": "2026-03-15"},
        )
        invalid_response = client.post(
            "/api/v1/what-if/simulations",
            json={
                "effective_on": "2026-03-15",
                "raw_material_shocks": [{"material_code": "RM-SYN-001"}],
            },
        )
    app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == {"results": []}
    assert service.calls[0]["effective_on"] == date(2026, 3, 15)
    assert invalid_response.status_code == 422


def test_knowledge_digest_chat_and_history_routes_use_service_contracts():
    app = create_app()
    knowledge = FakeKnowledgeService()

    class FakeKnowledgeRoutes:
        def sync_directory(self, docs_directory):
            assert docs_directory.name == "knowledge_docs"
            return {"documents_synced": 3, "chunks_synced": 7}

        def search(self, query_text, top_k, category):
            return knowledge.search(query_text, top_k, category)

    class FakeDigestGenerator:
        def generate(self, baseline_date, current_date, threshold_pct):
            return MonthlyDigestResponse(
                baseline_date=baseline_date.isoformat(),
                current_date=current_date.isoformat(),
                threshold_pct=str(threshold_pct),
                executive_summary="One synthetic breach needs review.",
                breached_count=1,
                top_breaches=[],
                negotiation_talking_points=[],
                governance_reminders=[],
            )

    class FakeCopilot:
        def chat(self, message, session_uuid=None):
            return CopilotChatResponse(
                session_uuid=session_uuid or "12345678-1234-5678-1234-567812345678",
                answer_markdown=f"Received: {message}",
                intents_used=[],
                policy_citations=[],
                numeric_facts=[],
                recommended_actions=[],
                tool_calls_made=[],
                iterations=1,
                prompt_tokens=1,
                completion_tokens=1,
                latency_ms=1,
            )

        def get_history(self, session_uuid):
            return {
                "session_uuid": session_uuid,
                "title": "Costing Copilot Session",
                "created_at": "2026-03-15T12:00:00+00:00",
                "messages": [],
            }

    app.dependency_overrides[get_knowledge_service] = FakeKnowledgeRoutes
    app.dependency_overrides[get_monthly_digest_generator] = FakeDigestGenerator
    app.dependency_overrides[get_unified_copilot] = FakeCopilot
    with TestClient(app) as client:
        sync = client.post("/api/v1/knowledge/sync")
        search = client.post(
            "/api/v1/knowledge/search",
            json={"query": "approval threshold", "category": "GOVERNANCE"},
        )
        digest = client.post(
            "/api/v1/reports/monthly-digest",
            json={
                "baseline_date": "2026-02-01",
                "current_date": "2026-03-01",
                "threshold_pct": "5.00",
            },
        )
        chat = client.post(
            "/api/v1/copilot/chat",
            json={"message": "Summarize synthetic policy."},
        )
        history = client.get(
            "/api/v1/copilot/chat/12345678-1234-5678-1234-567812345678"
        )
    app.dependency_overrides.clear()

    assert sync.status_code == 200
    assert sync.json() == {"documents_synced": 3, "chunks_synced": 7}
    assert search.status_code == 200
    assert search.json()["results"][0]["doc_code"] == "SYN-GOVERNANCE"
    assert digest.status_code == 200
    assert digest.json()["breached_count"] == 1
    assert chat.status_code == 200
    assert chat.json()["answer_markdown"] == "Received: Summarize synthetic policy."
    assert history.status_code == 200
    assert history.json()["messages"] == []
