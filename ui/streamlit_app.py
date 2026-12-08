"""Thin synthetic procurement demo; all application data comes from FastAPI."""

import os
from datetime import date
from typing import Any

import httpx
import streamlit as st

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
SAMPLE_QUOTE = """\
Supplier: Apex Synthetic Films
Site: North Packaging Plant
Material: Polyester Film 10 MIC
Unit Price: INR 108.0000 per KG
Effective From: 2026-03-01
"""


def _request(method: str, path: str, **kwargs: Any) -> Any | None:
    try:
        response = httpx.request(
            method,
            f"{API_BASE_URL}{path}",
            timeout=90,
            **kwargs,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        detail = error.response.text
        st.error(f"API returned {error.response.status_code}: {detail}")
        return None
    except httpx.HTTPError as error:
        st.error(f"Could not reach the FastAPI service: {error}")
        return None
    if not response.content:
        return {}
    return response.json()


def _render_chat_tab() -> None:
    st.subheader("Procurement Copilot")
    if "chat_messages" not in st.session_state:
        st.session_state.chat_messages = []
    for entry in st.session_state.chat_messages:
        with st.chat_message(entry["role"]):
            st.markdown(entry["content"])
            details = entry.get("details")
            if details:
                with st.expander("Grounding and tool evidence"):
                    st.write("Policy citations")
                    st.json(details.get("policy_citations", []))
                    st.write("Numeric facts")
                    st.json(details.get("numeric_facts", []))
                    st.write("Tool calls")
                    st.json(details.get("tool_calls_made", []))

    prompt = st.chat_input("Ask about synthetic costs or policies")
    if prompt:
        st.session_state.chat_messages.append(
            {"role": "user", "content": prompt}
        )
        payload = {"message": prompt}
        session_uuid = st.session_state.get("chat_session_uuid")
        if session_uuid:
            payload["session_uuid"] = session_uuid
        result = _request("POST", "/api/v1/ai/chat", json=payload)
        if result is not None:
            st.session_state.chat_session_uuid = result["session_uuid"]
            st.session_state.chat_messages.append(
                {
                    "role": "assistant",
                    "content": result["answer_markdown"],
                    "details": result,
                }
            )
            st.rerun()


def _render_variance_tab() -> None:
    st.subheader("Variance and Monthly Digest")
    col1, col2 = st.columns(2)
    with col1:
        baseline = st.date_input(
            "Baseline date",
            value=date(2026, 2, 15),
            key="variance_baseline",
        )
    with col2:
        current = st.date_input(
            "Current date",
            value=date(2026, 3, 15),
            key="variance_current",
        )
    if st.button("Scan variance breaches"):
        result = _request(
            "GET",
            "/api/v1/variances/breaches",
            params={
                "baseline_date": baseline.isoformat(),
                "current_date": current.isoformat(),
            },
        )
        if result is not None:
            st.dataframe(result.get("comparisons", []), use_container_width=True)
    if st.button("Generate monthly digest"):
        result = _request(
            "POST",
            "/api/v1/ai/monthly-digest",
            json={
                "baseline_date": baseline.isoformat(),
                "current_date": current.isoformat(),
            },
        )
        if result is not None:
            st.markdown(result["executive_summary"])
            st.json(result)


def _candidate_options(candidates: list[dict[str, Any]], current_id: int | None):
    options = [{"id": current_id, "label": "Keep current selection"}]
    for candidate in candidates:
        entity_id = candidate.get("entity_id")
        if entity_id is None:
            continue
        options.append(
            {
                "id": entity_id,
                "label": (
                    f"{candidate.get('entity_code')} — "
                    f"{candidate.get('canonical_text')} "
                    f"(score {candidate.get('combined_score')})"
                ),
            }
        )
    return options


def _render_review_item(batch_id: int, item: dict[str, Any]) -> None:
    item_id = item["id"]
    st.markdown(
        f"**Line {item['line_number']} — {item['extracted_material_text']}** "
        f"({item['review_status']}, confidence {item['confidence_score']})"
    )
    candidates = item.get("candidates_json", {})
    selections: dict[str, int | None] = {}
    columns = st.columns(3)
    for column, key, label, current_id in zip(
        columns,
        ("raw_material", "supplier", "site"),
        ("Raw material", "Supplier", "Site"),
        (
            item.get("matched_raw_material_id"),
            item.get("matched_supplier_id"),
            item.get("matched_site_id"),
        ),
        strict=True,
    ):
        options = _candidate_options(candidates.get(key, []), current_id)
        with column:
            selected = st.selectbox(
                label,
                options,
                format_func=lambda option: option["label"],
                key=f"review-{item_id}-{key}",
            )
            selections[key] = selected["id"]
    if st.button("Approve item", key=f"approve-{item_id}"):
        result = _request(
            "POST",
            f"/api/v1/ingestion/items/{item_id}/review",
            json={
                "matched_raw_material_id": selections["raw_material"],
                "matched_supplier_id": selections["supplier"],
                "matched_site_id": selections["site"],
                "approve": True,
            },
        )
        if result is not None:
            st.success(f"Item {item_id} is now {result['review_status']}.")
            st.rerun()


def _render_quote_tab() -> None:
    st.subheader("Quote Ingestion and Human Review")
    if st.button("Load synthetic sample quote"):
        st.session_state.quote_text = SAMPLE_QUOTE
    quote_text = st.text_area(
        "Fictional supplier quote",
        value=st.session_state.get("quote_text", SAMPLE_QUOTE),
        height=160,
        help="Use synthetic data only. Quote text is sent to the configured AI provider.",
    )
    source_name = st.text_input("Source label", "synthetic-demo-quote")
    if st.button("Extract and match quote"):
        result = _request(
            "POST",
            "/api/v1/ingestion/quotes",
            json={"source_name": source_name, "raw_text": quote_text},
        )
        if result is not None:
            st.session_state.quote_batch = result

    batch = st.session_state.get("quote_batch")
    if not batch:
        return
    st.caption(f"Batch {batch['id']} — {batch['status']}")
    st.dataframe(batch.get("items", []), use_container_width=True)
    for item in batch.get("items", []):
        if item["review_status"] == "NEEDS_REVIEW":
            with st.expander(f"Review quote line {item['line_number']}"):
                _render_review_item(batch["id"], item)
    if st.button("Commit eligible prices"):
        result = _request(
            "POST",
            f"/api/v1/ingestion/batches/{batch['id']}/commit",
        )
        if result is not None:
            st.success(
                f"Committed {len(result['committed_item_ids'])} approved items."
            )


def _render_what_if_and_metrics_tab() -> None:
    st.subheader("What-If Simulator")
    with st.form("what-if-scenario"):
        material_code = st.text_input("Raw material code", "RM-SYN-002")
        percentage_change = st.number_input(
            "Price change (%)",
            min_value=-99.0,
            max_value=500.0,
            value=15.0,
            step=0.5,
        )
        effective_on = st.date_input(
            "Effective date",
            value=date(2026, 3, 15),
            key="whatif_effective_date",
        )
        submitted = st.form_submit_button("Run unsaved simulation")
    if submitted:
        result = _request(
            "POST",
            "/api/v1/what-if/simulate",
            json={
                "effective_on": effective_on.isoformat(),
                "raw_material_shocks": [
                    {
                        "material_code": material_code,
                        "pct_change": str(percentage_change),
                    }
                ],
                "scenario_name": "Streamlit synthetic scenario",
            },
        )
        if result is not None:
            st.json(result)
    st.divider()
    st.subheader("AI Observability")
    metrics = _request("GET", "/api/v1/ai/metrics")
    if metrics is not None:
        columns = st.columns(4)
        columns[0].metric("AI runs", metrics["total_runs"])
        columns[1].metric("Average latency", f"{metrics['avg_latency_ms']:.1f} ms")
        columns[2].metric("Tokens", metrics["total_tokens"])
        columns[3].metric(
            "Estimated spend",
            f"${metrics['total_estimated_cost_usd']}",
        )
        st.caption(
            f"Guardrail overrides: {metrics['guardrail_overrides']} · "
            f"Blocked inputs: {metrics['guardrail_blocks']}"
        )


st.set_page_config(
    page_title="Synthetic Packaging Cost Copilot",
    layout="wide",
)
st.title("Packaging Cost AI")
st.caption("Deterministic costing, tool-grounded AI, and fictional data only.")
chat_tab, variance_tab, quote_tab, simulator_tab = st.tabs(
    [
        "Procurement Copilot",
        "Variance & Digest",
        "Quote Review",
        "What-If & Metrics",
    ]
)
with chat_tab:
    _render_chat_tab()
with variance_tab:
    _render_variance_tab()
with quote_tab:
    _render_quote_tab()
with simulator_tab:
    _render_what_if_and_metrics_tab()
