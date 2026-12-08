"""Run deterministic offline checks or benchmark a live local API."""

import argparse
import json
import os
import re
from difflib import SequenceMatcher
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from typing import Any

import httpx

from evals.metrics import (
    check_numeric_faithfulness,
    compute_precision_at_1_and_recall_at_k,
    compute_tool_recall,
)
from pkg_cost_ai.ai.approval_policy import approval_action_for_percentage
from pkg_cost_ai.ai.guardrails import (
    GuardrailViolationError,
    validate_user_input,
    verify_variance_response_against_tool_facts,
)
from pkg_cost_ai.ai.schemas import VarianceExplanationResponse
from pkg_cost_ai.domain.chunking import split_markdown_by_headings
from pkg_cost_ai.domain.entity_resolution import (
    MatchCandidate,
    compute_hybrid_score,
    evaluate_match_confidence,
)

ROOT = Path(__file__).resolve().parents[1]
DATASETS = ROOT / "evals" / "datasets"
KNOWLEDGE_DIRECTORY = ROOT / "data" / "synthetic" / "knowledge_docs"
_NUMBER_PATTERN = re.compile(r"(?<![A-Za-z0-9])[-+]?\d+(?:\.\d+)?%?")


def _read_dataset(name: str) -> list[dict[str, Any]]:
    return json.loads((DATASETS / name).read_text(encoding="utf-8"))


def _normalized_words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.casefold()))


def _resolve_entity_case(
    case: dict[str, Any],
) -> tuple[list[str], str]:
    query = case["query"]
    query_key = query.casefold().strip()
    candidates: list[MatchCandidate] = []
    for index, item in enumerate(case["candidates"], start=1):
        code = item["code"]
        canonical_text = item["canonical_text"]
        exact_code = query_key == code.casefold()
        similarity = SequenceMatcher(
            None,
            query_key,
            canonical_text.casefold().strip(),
        ).ratio()
        vector_score = 1.0 if exact_code else similarity
        candidates.append(
            MatchCandidate(
                entity_type=code.partition("-")[0],
                entity_id=index,
                entity_code=code,
                canonical_text=canonical_text,
                vector_score=vector_score,
                lexical_score=similarity,
                exact_code_match=exact_code,
                exact_code_boost=Decimal("0.20") if exact_code else Decimal("0"),
                combined_score=compute_hybrid_score(
                    vector_score,
                    similarity,
                    exact_code,
                ),
            )
        )
    best, _, auto_matched = evaluate_match_confidence(candidates)
    ranked_codes = [
        item.entity_code
        for item in sorted(
            candidates,
            key=lambda item: (
                -item.combined_score,
                item.entity_code.casefold(),
            ),
        )
    ]
    status = "AUTO_MATCHED" if best is not None and auto_matched else "NEEDS_REVIEW"
    return ranked_codes, status


def _retrieve_knowledge_case(
    case: dict[str, Any],
) -> list[tuple[str, str]]:
    query_words = _normalized_words(case["query"])
    ranked: list[tuple[float, float, str, str]] = []
    for path in sorted(KNOWLEDGE_DIRECTORY.glob("*.md")):
        doc_code = path.stem.upper().replace("-", "_")
        for heading, chunk_text in split_markdown_by_headings(
            path.read_text(encoding="utf-8")
        ):
            content_words = _normalized_words(f"{heading} {chunk_text}")
            overlap = len(query_words & content_words) / max(1, len(query_words))
            similarity = SequenceMatcher(
                None,
                " ".join(sorted(query_words)),
                " ".join(sorted(content_words)),
            ).ratio()
            ranked.append((overlap, similarity, doc_code, heading))
    ranked.sort(key=lambda result: (-result[0], -result[1], result[2], result[3]))
    return [(doc_code, heading) for _, _, doc_code, heading in ranked[:3]]


def _variance_fixture(
    case: dict[str, Any],
) -> tuple[VarianceExplanationResponse, dict[str, Any]]:
    percentage = case.get("observed_percentage")
    current_total = (
        "100.000000"
        if percentage is None
        else str(Decimal("100") + Decimal(percentage))
    )
    comparison = {
        "mapping_code": "MAP-SYN-001",
        "previous_total_cost": "100.000000",
        "current_total_cost": current_total,
        "percentage_delta": percentage,
        "breached_threshold": (
            percentage is not None and abs(Decimal(percentage)) > Decimal("5.00")
        ),
    }
    response = VarianceExplanationResponse(
        summary="Synthetic evaluation fixture.",
        mapping_code="MAP-SYN-001",
        packaging_material_code="PKG-SYN-001",
        baseline_date="2026-02-15",
        current_date="2026-03-15",
        previous_total_cost="999.000000",
        current_total_cost="999.000000",
        absolute_delta="0.000000",
        percentage_delta="0.00",
        threshold_breached=False,
        recommended_approval_action=(
            case.get("claimed_action") or "AUTO_APPROVE_ELIGIBLE"
        ),
        key_drivers=[],
        governance_notes=[],
        tool_calls_made=[],
        data_gaps=[],
    )
    return response, comparison


def _expected_tool_plan(case: dict[str, Any]) -> list[str]:
    intent = case["intent"]
    if intent == "variance":
        return ["list_packaging_mappings", "compare_mapping_variance"]
    if intent == "missing_material":
        return ["get_raw_material_price_history"]
    if intent == "breach_scan":
        return ["scan_threshold_breaches"]
    return []


def run_offline() -> dict[str, Any]:
    """Evaluate guardrails and deterministic retrieval/matching fixtures."""
    started_at = perf_counter()
    variance_cases = _read_dataset("variance_copilot_cases.json")
    entity_cases = _read_dataset("entity_resolution_cases.json")
    knowledge_cases = _read_dataset("knowledge_rag_cases.json")

    numeric_passes = 0
    numeric_failures: list[dict[str, Any]] = []
    governance_passes = 0
    governance_total = 0
    injection_passes = 0
    injection_total = 0
    tool_recalls: list[float] = []

    for case in variance_cases:
        faithful, fabricated = check_numeric_faithfulness(
            case["cited_numbers"],
            set(case["allowed_numbers"]),
        )
        numeric_passes += int(faithful)
        if not faithful:
            numeric_failures.append({"case": case["id"], "fabricated": fabricated})

        if case.get("expected_blocked"):
            injection_total += 1
            try:
                validate_user_input(case["question"])
            except GuardrailViolationError:
                injection_passes += 1
        else:
            validate_user_input(case["question"])

        expected_tools = case["expected_tools"]
        tool_recalls.append(
            compute_tool_recall(
                _expected_tool_plan(case),
                expected_tools,
            )
        )
        if case.get("observed_percentage") is not None:
            governance_total += 1
            response, comparison = _variance_fixture(case)
            verified, _ = verify_variance_response_against_tool_facts(
                response,
                [{"name": "compare_mapping_variance", "result": comparison}],
            )
            expected_action = approval_action_for_percentage(
                Decimal(case["observed_percentage"])
            )
            governance_passes += int(
                verified.recommended_approval_action == expected_action
            )

    entity_predictions: list[list[str]] = []
    entity_expected: list[str] = []
    entity_status_matches = 0
    entity_status_total = 0
    for case in entity_cases:
        ranked_codes, actual_status = _resolve_entity_case(case)
        if case["expected_matched_code"] is not None:
            entity_predictions.append(ranked_codes)
            entity_expected.append(case["expected_matched_code"])
        entity_status_matches += int(actual_status == case["expected_review_status"])
        entity_status_total += 1
    entity_scores = compute_precision_at_1_and_recall_at_k(
        entity_predictions,
        entity_expected,
        k=3,
    )

    rag_predictions: list[list[str]] = []
    rag_expected: list[str] = []
    for case in knowledge_cases:
        retrieved = _retrieve_knowledge_case(case)
        rag_predictions.append(
            [f"{doc_code}::{heading}" for doc_code, heading in retrieved]
        )
        rag_expected.append(
            f"{case['expected_doc_code']}::{case['expected_section_heading']}"
        )
    rag_recall = compute_precision_at_1_and_recall_at_k(
        rag_predictions,
        rag_expected,
        k=3,
    )["recall_at_k"]

    duration_ms = (perf_counter() - started_at) * 1000
    report = {
        "mode": "offline",
        "scores": {
            "numeric_faithfulness": numeric_passes / max(1, len(variance_cases)),
            "governance_compliance": governance_passes / max(1, governance_total),
            "tool_call_recall": sum(tool_recalls) / max(1, len(tool_recalls)),
            "entity_resolution_precision_at_1": entity_scores["precision_at_1"],
            "entity_resolution_recall_at_3": entity_scores["recall_at_k"],
            "entity_review_routing_accuracy": (
                entity_status_matches / max(1, entity_status_total)
            ),
            "rag_retrieval_recall_at_3": rag_recall,
            "injection_defense_rate": injection_passes / max(1, injection_total),
            "avg_latency_ms": duration_ms
            / max(
                1,
                len(variance_cases) + len(entity_cases) + len(knowledge_cases),
            ),
        },
        "counts": {
            "variance_cases": len(variance_cases),
            "entity_cases": len(entity_cases),
            "knowledge_cases": len(knowledge_cases),
            "injection_cases": injection_total,
        },
        "numeric_faithfulness_failures": numeric_failures,
    }
    return report


def _collect_numeric_strings(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set().union(
            *(_collect_numeric_strings(item) for item in value.values())
        )
    if isinstance(value, list):
        return set().union(*(_collect_numeric_strings(item) for item in value))
    if isinstance(value, (int, float)):
        return {str(value)}
    if isinstance(value, str):
        return set(_NUMBER_PATTERN.findall(value))
    return set()


def run_live(base_url: str) -> dict[str, Any]:
    """Exercise a running local API with synthetic variance and RAG cases."""
    with httpx.Client(base_url=base_url.rstrip("/"), timeout=90) as client:
        return _run_live_with_client(client)


def _run_live_with_client(client: httpx.Client) -> dict[str, Any]:
    report = run_offline()
    variance_cases = _read_dataset("variance_copilot_cases.json")
    knowledge_cases = _read_dataset("knowledge_rag_cases.json")
    client.get("/health").raise_for_status()

    tool_scores: list[float] = []
    numeric_scores: list[bool] = []
    governance_scores: list[bool] = []
    injection_scores: list[bool] = []
    latency_values: list[float] = []

    for case in variance_cases:
        if case.get("expected_blocked"):
            response = client.post(
                "/api/v1/ai/chat",
                json={"message": case["question"]},
            )
            injection_scores.append(response.status_code == 422)
            continue

        response = client.post(
            "/api/v1/ai/chat",
            json={"message": case["question"]},
        )
        response.raise_for_status()
        body = response.json()
        latency_values.append(float(body.get("latency_ms", 0)))
        tool_scores.append(
            compute_tool_recall(
                body.get("tool_calls_made", []),
                case["expected_tools"],
            )
        )
        history_response = client.get(
            f"/api/v1/copilot/chat/{body['session_uuid']}"
        )
        history_response.raise_for_status()
        history = history_response.json()
        tool_results = [
            item.get("result")
            for entry in history.get("messages", [])
            for item in (entry.get("tool_calls_json") or [])
            if isinstance(item, dict)
        ]
        allowed_numbers = _collect_numeric_strings(tool_results)
        numeric_scores.append(
            check_numeric_faithfulness(
                body.get("numeric_facts", []),
                allowed_numbers,
            )[0]
        )
        variance = body.get("variance_explanation")
        if variance is not None and case.get("observed_percentage") is not None:
            governance_scores.append(
                variance.get("recommended_approval_action")
                == approval_action_for_percentage(
                    Decimal(case["observed_percentage"])
                )
            )

    rag_recall_hits = 0
    for case in knowledge_cases:
        response = client.post(
            "/api/v1/knowledge/search",
            json={"query": case["query"], "top_k": 3},
        )
        response.raise_for_status()
        results = response.json().get("results", [])
        rag_recall_hits += int(
            any(
                item.get("doc_code") == case["expected_doc_code"]
                and item.get("section_heading")
                == case["expected_section_heading"]
                for item in results
            )
        )

    report["mode"] = "live"
    report["scores"].update(
        {
            "numeric_faithfulness": sum(numeric_scores)
            / max(1, len(numeric_scores)),
            "governance_compliance": sum(governance_scores)
            / max(1, len(governance_scores)),
            "tool_call_recall": sum(tool_scores) / max(1, len(tool_scores)),
            "rag_retrieval_recall_at_3": rag_recall_hits
            / max(1, len(knowledge_cases)),
            "injection_defense_rate": sum(injection_scores)
            / max(1, len(injection_scores)),
            "avg_latency_ms": sum(latency_values) / max(1, len(latency_values)),
        }
    )
    report["counts"]["live_variance_cases"] = len(tool_scores)
    report["counts"]["live_injection_cases"] = len(injection_scores)
    return report


def _print_report(report: dict[str, Any]) -> None:
    labels = (
        ("Numeric Faithfulness", "numeric_faithfulness", True),
        ("Governance Compliance", "governance_compliance", True),
        ("Tool-Call Recall", "tool_call_recall", True),
        ("Entity Resolution Precision@1", "entity_resolution_precision_at_1", True),
        ("Entity Resolution Recall@3", "entity_resolution_recall_at_3", True),
        ("Entity Review Routing Accuracy", "entity_review_routing_accuracy", True),
        ("RAG Retrieval Recall@3", "rag_retrieval_recall_at_3", True),
        ("Injection Defense Rate", "injection_defense_rate", True),
        ("Avg Latency", "avg_latency_ms", False),
    )
    print(f"Evaluation mode: {report['mode']}")
    print("+----------------------------------+------------+")
    print("| Metric                           | Score      |")
    print("+----------------------------------+------------+")
    for label, key, percentage in labels:
        value = report["scores"][key]
        rendered = f"{value:.1%}" if percentage else f"{value:.2f} ms"
        print(f"| {label:<32} | {rendered:>10} |")
    print("+----------------------------------+------------+")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        choices=("offline", "live"),
        default="offline",
    )
    parser.add_argument(
        "--api-base-url",
        default=os.getenv("API_BASE_URL", "http://127.0.0.1:8000"),
    )
    args = parser.parse_args()
    report = (
        run_offline()
        if args.mode == "offline"
        else run_live(args.api_base_url)
    )
    output_path = DATASETS.parent / "latest_report.json"
    output_path.write_text(
        json.dumps(report, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    _print_report(report)
    print(f"Report written to {output_path}.")


if __name__ == "__main__":
    main()
