"""Request and response models for quote ingestion and review."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class QuoteIngestRequest(BaseModel):
    source_name: str = Field(min_length=1, max_length=160)
    raw_text: str = Field(min_length=1, max_length=50000)

    @field_validator("source_name", "raw_text")
    @classmethod
    def require_nonblank_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("This field must not be blank.")
        return normalized


class QuoteItemReviewRequest(BaseModel):
    matched_raw_material_id: int | None = Field(default=None, gt=0)
    matched_supplier_id: int | None = Field(default=None, gt=0)
    matched_site_id: int | None = Field(default=None, gt=0)
    approve: bool


class QuoteIngestionItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    batch_id: int
    line_number: int
    extracted_material_text: str
    extracted_supplier_text: str
    extracted_site_text: str | None
    unit_price: Decimal
    currency: str
    unit_of_measure: str
    effective_from: date
    effective_to: date | None
    matched_raw_material_id: int | None
    matched_supplier_id: int | None
    matched_site_id: int | None
    confidence_score: Decimal
    candidates_json: dict[str, object]
    review_status: Literal[
        "AUTO_MATCHED",
        "NEEDS_REVIEW",
        "APPROVED",
        "REJECTED",
        "COMMITTED",
    ]
    created_at: datetime


class QuoteIngestionBatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_name: str
    status: Literal["PROCESSED", "PARTIAL_REVIEW", "COMMITTED"]
    created_at: datetime
    items: list[QuoteIngestionItemResponse]


class CatalogSyncResponse(BaseModel):
    synced_count: int


class QuoteBatchCommitResponse(BaseModel):
    batch_id: int
    status: Literal["PROCESSED", "PARTIAL_REVIEW", "COMMITTED"]
    committed_item_ids: list[int]
