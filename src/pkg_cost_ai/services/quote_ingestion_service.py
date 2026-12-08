"""Quote extraction, catalog matching, review, and price-commit workflows."""

import math
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from pkg_cost_ai.ai.ingestion import (
    AIResponseError,
    EmbeddingClient,
    QuoteExtractor,
)
from pkg_cost_ai.core.config import AIConfigurationError
from pkg_cost_ai.domain.entity_resolution import (
    MatchCandidate,
    determine_item_routing,
    evaluate_match_confidence,
)
from pkg_cost_ai.infrastructure.database.models.ingestion import (
    CATALOG_EMBEDDING_DIM,
)
from pkg_cost_ai.repositories.catalog_search_repository import (
    ENTITY_TYPES,
    CatalogSearchRepository,
)
from pkg_cost_ai.infrastructure.database.models import (
    QuoteIngestionBatch,
    QuoteIngestionItem,
)
from pkg_cost_ai.repositories.ingestion_repository import IngestionRepository


class QuoteIngestionService:
    """Coordinate model calls outside transactions and persist results safely."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        quote_extractor: QuoteExtractor,
        embedding_client: EmbeddingClient,
        embedding_dim: int = CATALOG_EMBEDDING_DIM,
    ) -> None:
        if embedding_dim != CATALOG_EMBEDDING_DIM:
            raise AIConfigurationError(
                f"EMBEDDING_DIM must be {CATALOG_EMBEDDING_DIM} to match the "
                "catalog_embedding schema."
            )
        self._session_factory = session_factory
        self._quote_extractor = quote_extractor
        self._embedding_client = embedding_client
        self._embedding_dim = embedding_dim

    def sync_catalog_embeddings(self) -> int:
        with self._session_factory.begin() as session:
            entries = CatalogSearchRepository(
                session
            ).load_active_catalog_entries()

        vectors = self._embed([entry.canonical_text for entry in entries])
        grouped: dict[str, list[dict[str, object]]] = {
            entity_type: [] for entity_type in ENTITY_TYPES
        }
        for entry, vector in zip(entries, vectors, strict=True):
            grouped[entry.entity_type].append(
                {
                    "entity_id": entry.entity_id,
                    "entity_code": entry.entity_code,
                    "canonical_text": entry.canonical_text,
                    "embedding": vector,
                }
            )

        with self._session_factory.begin() as session:
            repository = CatalogSearchRepository(session)
            return sum(
                repository.replace_catalog_embeddings(entity_type, values)
                for entity_type, values in grouped.items()
            )

    def ingest_quote(self, source_name: str, raw_text: str) -> dict[str, Any]:
        normalized_source = source_name.strip()
        if not normalized_source:
            raise ValueError("source_name must not be blank.")
        if not raw_text.strip():
            raise ValueError("Quote text must not be blank.")

        extracted_lines = self._quote_extractor.extract(raw_text)
        search_requests: list[tuple[str, str]] = []
        for line in extracted_lines:
            search_requests.extend(
                [
                    ("RAW_MATERIAL", line.material_text),
                    ("SUPPLIER", line.supplier_text),
                ]
            )
            if line.site_text is not None:
                search_requests.append(("SITE", line.site_text))
        unique_search_requests = list(dict.fromkeys(search_requests))
        vectors = self._embed([text for _, text in unique_search_requests])
        request_vectors = dict(zip(unique_search_requests, vectors, strict=True))

        prepared_items: list[dict[str, Any]] = []
        with self._session_factory.begin() as session:
            search_repository = CatalogSearchRepository(session)
            for line in extracted_lines:
                raw_candidates = search_repository.hybrid_search(
                    "RAW_MATERIAL",
                    line.material_text,
                    request_vectors[("RAW_MATERIAL", line.material_text)],
                )
                supplier_candidates = search_repository.hybrid_search(
                    "SUPPLIER",
                    line.supplier_text,
                    request_vectors[("SUPPLIER", line.supplier_text)],
                )
                site_candidates = (
                    search_repository.hybrid_search(
                        "SITE",
                        line.site_text,
                        request_vectors[("SITE", line.site_text)],
                    )
                    if line.site_text is not None
                    else []
                )

                raw_result = evaluate_match_confidence(raw_candidates)
                supplier_result = evaluate_match_confidence(supplier_candidates)
                site_result = (
                    evaluate_match_confidence(site_candidates)
                    if line.site_text is not None
                    else None
                )
                review_status, confidence = determine_item_routing(
                    raw_result,
                    supplier_result,
                    site_result,
                )
                prepared_items.append(
                    {
                        "line_number": line.line_number,
                        "extracted_material_text": line.material_text,
                        "extracted_supplier_text": line.supplier_text,
                        "extracted_site_text": line.site_text,
                        "unit_price": line.unit_price,
                        "currency": line.currency,
                        "unit_of_measure": line.unit_of_measure,
                        "effective_from": line.effective_from,
                        "effective_to": line.effective_to,
                        "matched_raw_material_id": (
                            raw_result[0].entity_id
                            if raw_result[0] is not None
                            else None
                        ),
                        "matched_supplier_id": (
                            supplier_result[0].entity_id
                            if supplier_result[0] is not None
                            else None
                        ),
                        "matched_site_id": (
                            site_result[0].entity_id
                            if site_result is not None and site_result[0] is not None
                            else None
                        ),
                        "confidence_score": confidence,
                        "candidates_json": {
                            "raw_material": _candidate_snapshots(raw_candidates),
                            "supplier": _candidate_snapshots(supplier_candidates),
                            "site": _candidate_snapshots(site_candidates),
                        },
                        "review_status": review_status,
                    }
                )

            batch = IngestionRepository(session).create_batch_with_items(
                normalized_source,
                raw_text,
                prepared_items,
            )
            return _batch_snapshot(batch)

    def get_batch(self, batch_id: int) -> dict[str, Any]:
        with self._session_factory.begin() as session:
            batch = IngestionRepository(session).get_batch_with_items(batch_id)
            if batch is None:
                raise LookupError(f"Quote ingestion batch {batch_id} was not found.")
            return _batch_snapshot(batch)

    def review_item(
        self,
        item_id: int,
        matched_raw_material_id: int | None,
        matched_supplier_id: int | None,
        matched_site_id: int | None,
        approve: bool,
    ) -> dict[str, Any]:
        with self._session_factory.begin() as session:
            item = IngestionRepository(session).update_item_review(
                item_id,
                matched_raw_material_id,
                matched_supplier_id,
                matched_site_id,
                approve,
            )
            return _item_snapshot(item)

    def commit_batch(self, batch_id: int) -> dict[str, Any]:
        with self._session_factory.begin() as session:
            batch, committed_item_ids = (
                IngestionRepository(session).commit_approved_items_to_prices(
                    batch_id
                )
            )
            return {
                "batch_id": batch.id,
                "status": batch.status,
                "committed_item_ids": committed_item_ids,
            }

    def _embed(self, texts: list[str]) -> list[list[float]]:
        vectors = self._embedding_client.embed_texts(texts)
        if len(vectors) != len(texts):
            raise AIResponseError(
                "The embedding provider returned an unexpected number of vectors."
            )
        for vector in vectors:
            if len(vector) != self._embedding_dim:
                raise AIResponseError(
                    "The embedding provider returned a vector with an unexpected "
                    "dimension."
                )
            if any(not math.isfinite(value) for value in vector):
                raise AIResponseError(
                    "The embedding provider returned a non-finite vector value."
                )
        return vectors


def _candidate_snapshots(
    candidates: list[MatchCandidate],
) -> list[dict[str, object]]:
    return [
        {
            "entity_type": candidate.entity_type,
            "entity_id": candidate.entity_id,
            "entity_code": candidate.entity_code,
            "canonical_text": candidate.canonical_text,
            "vector_score": str(candidate.vector_score),
            "lexical_score": str(candidate.lexical_score),
            "exact_code_match": candidate.exact_code_match,
            "exact_code_boost": str(candidate.exact_code_boost),
            "combined_score": str(candidate.combined_score),
        }
        for candidate in candidates
    ]


def _batch_snapshot(batch: QuoteIngestionBatch) -> dict[str, Any]:
    return {
        "id": batch.id,
        "source_name": batch.source_name,
        "status": batch.status,
        "created_at": batch.created_at,
        "items": [_item_snapshot(item) for item in batch.items],
    }


def _item_snapshot(item: QuoteIngestionItem) -> dict[str, Any]:
    return {
        "id": item.id,
        "batch_id": item.batch_id,
        "line_number": item.line_number,
        "extracted_material_text": item.extracted_material_text,
        "extracted_supplier_text": item.extracted_supplier_text,
        "extracted_site_text": item.extracted_site_text,
        "unit_price": item.unit_price,
        "currency": item.currency,
        "unit_of_measure": item.unit_of_measure,
        "effective_from": item.effective_from,
        "effective_to": item.effective_to,
        "matched_raw_material_id": item.matched_raw_material_id,
        "matched_supplier_id": item.matched_supplier_id,
        "matched_site_id": item.matched_site_id,
        "confidence_score": item.confidence_score,
        "candidates_json": item.candidates_json,
        "review_status": item.review_status,
        "created_at": item.created_at,
    }
