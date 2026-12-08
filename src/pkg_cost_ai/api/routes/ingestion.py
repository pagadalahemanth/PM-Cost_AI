"""Quote ingestion, catalog sync, human review, and price-commit endpoints."""

from fastapi import APIRouter, Depends, HTTPException

from pkg_cost_ai.api.dependencies import get_quote_ingestion_service
from pkg_cost_ai.api.ingestion_schemas import (
    CatalogSyncResponse,
    QuoteBatchCommitResponse,
    QuoteIngestRequest,
    QuoteIngestionBatchResponse,
    QuoteIngestionItemResponse,
    QuoteItemReviewRequest,
)
from pkg_cost_ai.domain.exceptions import DomainError
from pkg_cost_ai.services import QuoteIngestionService

router = APIRouter(prefix="/api/v1/ingestion", tags=["quote-ingestion"])


@router.post("/catalog/sync", response_model=CatalogSyncResponse)
def sync_catalog(
    service: QuoteIngestionService = Depends(get_quote_ingestion_service),
) -> CatalogSyncResponse:
    return CatalogSyncResponse(synced_count=service.sync_catalog_embeddings())


@router.post("/quotes", response_model=QuoteIngestionBatchResponse)
def ingest_quote(
    request: QuoteIngestRequest,
    service: QuoteIngestionService = Depends(get_quote_ingestion_service),
) -> QuoteIngestionBatchResponse:
    return QuoteIngestionBatchResponse.model_validate(
        service.ingest_quote(request.source_name, request.raw_text)
    )


@router.get(
    "/batches/{batch_id}",
    response_model=QuoteIngestionBatchResponse,
)
def get_quote_batch(
    batch_id: int,
    service: QuoteIngestionService = Depends(get_quote_ingestion_service),
) -> QuoteIngestionBatchResponse:
    try:
        return QuoteIngestionBatchResponse.model_validate(
            service.get_batch(batch_id)
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post(
    "/items/{item_id}/review",
    response_model=QuoteIngestionItemResponse,
)
def review_quote_item(
    item_id: int,
    request: QuoteItemReviewRequest,
    service: QuoteIngestionService = Depends(get_quote_ingestion_service),
) -> QuoteIngestionItemResponse:
    try:
        result = service.review_item(
            item_id,
            request.matched_raw_material_id,
            request.matched_supplier_id,
            request.matched_site_id,
            request.approve,
        )
        return QuoteIngestionItemResponse.model_validate(result)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except DomainError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post(
    "/batches/{batch_id}/commit",
    response_model=QuoteBatchCommitResponse,
)
def commit_quote_batch(
    batch_id: int,
    service: QuoteIngestionService = Depends(get_quote_ingestion_service),
) -> QuoteBatchCommitResponse:
    try:
        return QuoteBatchCommitResponse.model_validate(
            service.commit_batch(batch_id)
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except DomainError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
