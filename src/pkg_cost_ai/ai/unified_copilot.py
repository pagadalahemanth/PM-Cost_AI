"""Persistent multi-turn assistant over read-only costing and policy tools."""

import json
from time import perf_counter
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session, sessionmaker

from pkg_cost_ai.ai.ingestion import AIResponseError
from pkg_cost_ai.ai.guardrails import (
    validate_user_input,
    verify_variance_response_against_tool_facts,
)
from pkg_cost_ai.ai.llm_client import LLMClient
from pkg_cost_ai.ai.schemas import (
    CopilotChatResponse,
    PolicyCitation,
    VarianceExplanationResponse,
)
from pkg_cost_ai.ai.unified_tools import UnifiedCopilotToolSuite
from pkg_cost_ai.core.telemetry import record_tool_calls, set_guardrail_status
from pkg_cost_ai.infrastructure.database.models import ChatMessage, ChatSession
from pkg_cost_ai.repositories.chat_repository import ChatRepository

_MAX_TOOL_CALLS = 20


class _CopilotDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer_markdown: str = Field(min_length=1)
    numeric_facts: list[str]
    recommended_actions: list[str]
    variance_explanation: VarianceExplanationResponse | None


_DRAFT_SCHEMA = _CopilotDraft.model_json_schema()
_SYSTEM_PROMPT = f"""\
You are a synthetic packaging-cost copilot. Use the supplied read-only tools to
retrieve evidence whenever the user asks about stored calculations, policies,
or hypothetical costs. Never invent or mentally recalculate numbers. Cite
retrieved policy sections and include numeric facts only when returned by tools.
Do not claim that a what-if simulation changed saved data; it is in-memory only.
When variance comparison tools return a record, include its facts in
variance_explanation; otherwise set variance_explanation to null.
Final responses must be JSON matching this schema:
{json.dumps(_DRAFT_SCHEMA, separators=(",", ":"))}
"""

ChatRepositoryFactory = Callable[[Session], ChatRepository]


class UnifiedCopilot:
    """Run a bounded tool loop and persist both user and assistant turns."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        llm_client: LLMClient,
        tool_suite: UnifiedCopilotToolSuite,
        max_iterations: int = 8,
        chat_repository_factory: ChatRepositoryFactory = ChatRepository,
    ) -> None:
        if max_iterations < 1:
            raise ValueError("max_iterations must be at least one.")
        self._session_factory = session_factory
        self._llm_client = llm_client
        self._tool_suite = tool_suite
        self._max_iterations = max_iterations
        self._chat_repository_factory = chat_repository_factory

    def chat(
        self,
        message: str,
        session_uuid: str | None = None,
    ) -> CopilotChatResponse:
        message = validate_user_input(message)
        with self._session_factory.begin() as session:
            repository = self._chat_repository_factory(session)
            chat_session = repository.get_or_create_session(session_uuid)
            repository.append_message(chat_session.id, "user", message)
            recent_messages = repository.list_recent_messages(
                chat_session.id,
                limit=10,
            )
            conversation_uuid = chat_session.session_uuid
            context = [
                {"role": item.role, "content": item.content}
                for item in recent_messages
            ]

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            *context,
        ]
        tool_calls_made: list[str] = []
        tool_events: list[dict[str, Any]] = []
        tool_results: list[tuple[str, Any]] = []
        prompt_tokens = 0
        completion_tokens = 0
        final_requested = False
        correction_used = False
        started_at = perf_counter()

        for iteration in range(1, self._max_iterations + 1):
            response = self._llm_client.complete(
                messages=messages,
                tools=(
                    None
                    if final_requested
                    else self._tool_suite.get_tool_definitions()
                ),
                response_schema=_DRAFT_SCHEMA if final_requested else None,
            )
            prompt_tokens += response.prompt_tokens
            completion_tokens += response.completion_tokens

            if response.tool_calls:
                if final_requested:
                    raise AIResponseError(
                        "The unified copilot requested tools during final synthesis."
                    )
                if len(tool_calls_made) + len(response.tool_calls) > _MAX_TOOL_CALLS:
                    raise AIResponseError(
                        f"The unified copilot exceeded {_MAX_TOOL_CALLS} tool calls."
                    )
                record_tool_calls(len(response.tool_calls))
                messages.append(
                    {
                        "role": "assistant",
                        "content": response.content,
                        "tool_calls": [
                            {
                                "id": tool_call.id,
                                "type": "function",
                                "function": {
                                    "name": tool_call.name,
                                    "arguments": tool_call.arguments_json,
                                },
                            }
                            for tool_call in response.tool_calls
                        ],
                    }
                )
                for tool_call in response.tool_calls:
                    tool_calls_made.append(tool_call.name)
                    output = self._tool_suite.execute(
                        tool_call.name,
                        tool_call.arguments_json,
                    )
                    try:
                        parsed_output = json.loads(output)
                    except json.JSONDecodeError as error:
                        raise AIResponseError(
                            f"Tool {tool_call.name!r} returned invalid JSON."
                        ) from error
                    tool_results.append((tool_call.name, parsed_output))
                    tool_events.append(
                        {
                            "name": tool_call.name,
                            "arguments": tool_call.arguments_json,
                            "result": parsed_output,
                        }
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": output,
                        }
                    )
                continue

            if final_requested:
                try:
                    draft = _CopilotDraft.model_validate_json(
                        response.content or ""
                    )
                except ValidationError as error:
                    if correction_used:
                        raise AIResponseError(
                            "The unified copilot did not return valid structured "
                            "data after one correction attempt."
                        ) from error
                    correction_used = True
                    messages.extend(
                        [
                            {
                                "role": "assistant",
                                "content": response.content or "",
                            },
                            {
                                "role": "user",
                                "content": (
                                    "Correct the previous response. Return one JSON "
                                    "object matching the supplied schema. Use only "
                                    "facts from the retrieved tool results."
                                ),
                            },
                        ]
                    )
                    continue
                observed_tool_outputs = [
                    {"name": name, "result": result}
                    for name, result in tool_results
                ]
                has_variance_facts = _has_variance_comparison(tool_results)
                if has_variance_facts and draft.variance_explanation is None:
                    if correction_used:
                        raise AIResponseError(
                            "The unified copilot omitted the structured variance "
                            "explanation after one correction attempt."
                        )
                    correction_used = True
                    messages.extend(
                        [
                            {
                                "role": "assistant",
                                "content": response.content or "",
                            },
                            {
                                "role": "user",
                                "content": (
                                    "Include variance_explanation using the exact "
                                    "matching tool record, or null only when no "
                                    "variance comparison record was returned."
                                ),
                            },
                        ]
                    )
                    continue
                result = _ground_response(
                    draft,
                    conversation_uuid,
                    tool_calls_made,
                    tool_results,
                    observed_tool_outputs,
                    iterations=iteration,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    latency_ms=(perf_counter() - started_at) * 1000,
                )
                with self._session_factory.begin() as session:
                    repository = self._chat_repository_factory(session)
                    persisted_session = repository.get_session_by_uuid(
                        conversation_uuid
                    )
                    if persisted_session is None:
                        raise LookupError(
                            "The copilot conversation disappeared before its "
                            "assistant response could be saved."
                        )
                    repository.append_message(
                        persisted_session.id,
                        "assistant",
                        result.answer_markdown,
                        structured_payload=result.model_dump(mode="json"),
                        tool_calls_json=tool_events,
                    )
                return result

            final_requested = True
            messages.extend(
                [
                    {"role": "assistant", "content": response.content or ""},
                    {
                        "role": "user",
                        "content": (
                            "Now return the final structured JSON response using "
                            "only the verified conversation and tool results."
                        ),
                    },
                ]
            )

        raise AIResponseError(
            f"Unified copilot exceeded max_iterations={self._max_iterations}."
        )

    def get_history(self, session_uuid: str) -> dict[str, Any]:
        with self._session_factory.begin() as session:
            repository = self._chat_repository_factory(session)
            chat_session = repository.get_session_by_uuid(session_uuid)
            if chat_session is None:
                raise LookupError(f"Chat session {session_uuid} was not found.")
            messages = repository.list_messages(chat_session.id)
            return _history_snapshot(chat_session, messages)


def _ground_response(
    draft: _CopilotDraft,
    session_uuid: str,
    tool_calls_made: list[str],
    tool_results: list[tuple[str, Any]],
    observed_tool_outputs: list[dict[str, Any]],
    *,
    iterations: int,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: float,
) -> CopilotChatResponse:
    citations: list[PolicyCitation] = []
    seen_citations: set[tuple[str, str]] = set()
    for tool_name, result in tool_results:
        if tool_name != "search_costing_policies" or not isinstance(result, list):
            continue
        for item in result:
            if not isinstance(item, dict):
                continue
            doc_code = item.get("doc_code")
            heading = item.get("section_heading")
            score = item.get("score")
            if not all(isinstance(value, str) for value in (doc_code, heading, score)):
                continue
            key = (doc_code, heading)
            if key not in seen_citations:
                citations.append(
                    PolicyCitation(
                        doc_code=doc_code,
                        section_heading=heading,
                        relevance_score=score,
                    )
                )
                seen_citations.add(key)

    serialized_results = json.dumps(tool_results, sort_keys=True, default=str)
    numeric_facts = [
        fact
        for fact in draft.numeric_facts
        if fact.strip() and fact in serialized_results
    ]
    guardrail_warnings: list[str] = []
    variance_explanation = draft.variance_explanation
    if variance_explanation is not None:
        variance_explanation, guardrail_warnings = (
            verify_variance_response_against_tool_facts(
                variance_explanation,
                observed_tool_outputs,
            )
        )
        if not _has_variance_comparison(tool_results):
            variance_explanation = None
        elif guardrail_warnings and guardrail_warnings[0].startswith(
            "Variance claims could not be verified"
        ):
            variance_explanation = None
    if len(numeric_facts) < len(draft.numeric_facts):
        guardrail_warnings.append(
            "Unverified numeric facts were omitted from the structured response."
        )
        set_guardrail_status("OVERRIDDEN")
    return CopilotChatResponse(
        session_uuid=session_uuid,
        answer_markdown=draft.answer_markdown,
        intents_used=list(dict.fromkeys(tool_calls_made)),
        policy_citations=citations,
        numeric_facts=list(dict.fromkeys(numeric_facts)),
        recommended_actions=draft.recommended_actions,
        tool_calls_made=tool_calls_made,
        variance_explanation=variance_explanation,
        guardrail_warnings=guardrail_warnings,
        iterations=iterations,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=latency_ms,
    )


def _has_variance_comparison(
    tool_results: list[tuple[str, Any]],
) -> bool:
    for tool_name, result in tool_results:
        if tool_name == "compare_mapping_variance":
            if isinstance(result, dict) and "mapping_code" in result:
                return True
        if tool_name == "scan_threshold_breaches" and isinstance(result, list):
            if any(
                isinstance(item, dict) and "mapping_code" in item
                for item in result
            ):
                return True
    return False


def _history_snapshot(
    chat_session: ChatSession,
    messages: list[ChatMessage],
) -> dict[str, Any]:
    return {
        "session_uuid": chat_session.session_uuid,
        "title": chat_session.title,
        "created_at": chat_session.created_at,
        "messages": [
            {
                "id": message.id,
                "role": message.role,
                "content": message.content,
                "structured_payload": message.structured_payload,
                "tool_calls_json": message.tool_calls_json,
                "created_at": message.created_at,
            }
            for message in messages
        ],
    }
