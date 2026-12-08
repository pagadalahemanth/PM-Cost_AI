"""Persistence and approval-gated price commits for supplier quote ingestion."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from pkg_cost_ai.domain.exceptions import (
    InvalidQuoteReviewError,
)
from pkg_cost_ai.domain.price_intervals import (
    EffectivePriceInterval,
    prior_intervals_to_close,
)
from pkg_cost_ai.infrastructure.database.models import (
    QuoteIngestionBatch,
    QuoteIngestionItem,
    RawMaterial,
    RawMaterialPrice,
    Site,
    Supplier,
)

AUTO_MATCHED = "AUTO_MATCHED"
NEEDS_REVIEW = "NEEDS_REVIEW"
APPROVED = "APPROVED"
REJECTED = "REJECTED"
COMMITTED = "COMMITTED"


class IngestionRepository:
    """Own ingestion batch, item review, and effective-price persistence."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create_batch_with_items(
        self,
        source_name: str,
        raw_text: str,
        item_values: list[dict[str, Any]],
    ) -> QuoteIngestionBatch:
        if not item_values:
            raise InvalidQuoteReviewError(
                "A quote batch must contain at least one extracted line."
            )
        status = (
            "PROCESSED"
            if all(item["review_status"] == AUTO_MATCHED for item in item_values)
            else "PARTIAL_REVIEW"
        )
        batch = QuoteIngestionBatch(
            source_name=source_name,
            raw_text=raw_text,
            status=status,
        )
        batch.items = [
            QuoteIngestionItem(batch=batch, **item_values_item)
            for item_values_item in item_values
        ]
        self._session.add(batch)
        self._session.flush()
        return batch

    def get_batch_with_items(self, batch_id: int) -> QuoteIngestionBatch | None:
        return self._load_batch(batch_id, lock=False)

    def _load_batch(
        self,
        batch_id: int,
        *,
        lock: bool,
    ) -> QuoteIngestionBatch | None:
        statement = (
            select(QuoteIngestionBatch)
            .options(selectinload(QuoteIngestionBatch.items))
            .where(QuoteIngestionBatch.id == batch_id)
        )
        if lock:
            statement = statement.with_for_update()
        return self._session.scalar(statement)

    def get_item(self, item_id: int) -> QuoteIngestionItem | None:
        return self._session.get(QuoteIngestionItem, item_id)

    def update_item_review(
        self,
        item_id: int,
        matched_raw_material_id: int | None,
        matched_supplier_id: int | None,
        matched_site_id: int | None,
        approve: bool,
    ) -> QuoteIngestionItem:
        batch_id = self._session.scalar(
            select(QuoteIngestionItem.batch_id).where(
                QuoteIngestionItem.id == item_id
            )
        )
        if batch_id is None:
            raise LookupError(f"Quote ingestion item {item_id} was not found.")
        batch = self._load_batch(batch_id, lock=True)
        if batch is None:
            raise LookupError(f"Quote ingestion item {item_id} was not found.")
        item = self._session.scalar(
            select(QuoteIngestionItem)
            .where(QuoteIngestionItem.id == item_id)
            .with_for_update()
        )
        if item is None:
            raise LookupError(f"Quote ingestion item {item_id} was not found.")
        if item.review_status == COMMITTED or batch.status == "COMMITTED":
            raise InvalidQuoteReviewError(
                "A committed quote item cannot be reviewed again."
            )
        if approve:
            if matched_raw_material_id is None or matched_supplier_id is None:
                raise InvalidQuoteReviewError(
                    "Approval requires a raw material and supplier match."
                )
            _require_active_entity(
                self._session,
                RawMaterial,
                matched_raw_material_id,
                "raw material",
            )
            _require_active_entity(
                self._session,
                Supplier,
                matched_supplier_id,
                "supplier",
            )
            if matched_site_id is not None:
                _require_active_entity(
                    self._session,
                    Site,
                    matched_site_id,
                    "site",
                )

        item.matched_raw_material_id = matched_raw_material_id
        item.matched_supplier_id = matched_supplier_id
        item.matched_site_id = matched_site_id
        item.review_status = APPROVED if approve else REJECTED
        self._update_batch_status(batch)
        self._session.flush()
        return item

    def commit_approved_items_to_prices(
        self,
        batch_id: int,
    ) -> tuple[QuoteIngestionBatch, list[int]]:
        batch = self._load_batch(batch_id, lock=True)
        if batch is None:
            raise LookupError(f"Quote ingestion batch {batch_id} was not found.")
        if batch.status == "COMMITTED":
            return batch, [
                item.id for item in batch.items if item.review_status == COMMITTED
            ]

        committed_ids: list[int] = []
        eligible_items = sorted(
            (
                item
                for item in batch.items
                if item.review_status in (AUTO_MATCHED, APPROVED)
            ),
            key=lambda item: (item.effective_from, item.line_number),
        )
        for item in eligible_items:
            if (
                item.matched_raw_material_id is None
                or item.matched_supplier_id is None
            ):
                raise InvalidQuoteReviewError(
                    "A price cannot be committed without material and supplier matches."
                )
            self._commit_price(item)
            item.review_status = COMMITTED
            self._session.flush()
            committed_ids.append(item.id)

        self._update_batch_status(batch)
        self._session.flush()
        return batch, committed_ids

    def _commit_price(self, item: QuoteIngestionItem) -> None:
        material_id = item.matched_raw_material_id
        supplier_id = item.matched_supplier_id
        if material_id is None or supplier_id is None:
            raise InvalidQuoteReviewError(
                "A price requires a raw material and supplier match."
            )
        material = self._session.scalar(
            select(RawMaterial)
            .where(RawMaterial.id == material_id)
            .with_for_update()
        )
        if material is None or not material.active:
            raise InvalidQuoteReviewError(
                "The selected raw material does not exist or is inactive."
            )
        supplier = self._session.scalar(
            select(Supplier)
            .where(Supplier.id == supplier_id)
            .with_for_update()
        )
        if supplier is None or not supplier.active:
            raise InvalidQuoteReviewError(
                "The selected supplier does not exist or is inactive."
            )
        if item.matched_site_id is not None:
            site = self._session.scalar(
                select(Site)
                .where(Site.id == item.matched_site_id)
                .with_for_update()
            )
            if site is None or not site.active:
                raise InvalidQuoteReviewError(
                    "The selected site does not exist or is inactive."
                )
        scope = [
            RawMaterialPrice.raw_material_id == material_id,
            RawMaterialPrice.supplier_id == supplier_id,
            RawMaterialPrice.currency == item.currency,
            RawMaterialPrice.unit_of_measure == item.unit_of_measure,
        ]
        if item.matched_site_id is None:
            scope.append(RawMaterialPrice.site_id.is_(None))
        else:
            scope.append(RawMaterialPrice.site_id == item.matched_site_id)

        existing_prices = list(
            self._session.scalars(
                select(RawMaterialPrice)
                .where(*scope)
                .with_for_update()
            )
        )
        intervals_to_close = prior_intervals_to_close(
            item.effective_from,
            item.effective_to,
            [
                EffectivePriceInterval(
                    price_id=existing.id,
                    effective_from=existing.effective_from,
                    effective_to=existing.effective_to,
                )
                for existing in existing_prices
            ],
        )
        if intervals_to_close:
            existing_by_id = {
                existing.id: existing for existing in existing_prices
            }
            for price_id in intervals_to_close:
                existing_by_id[price_id].effective_to = item.effective_from
            self._session.flush()

        self._session.add(
            RawMaterialPrice(
                raw_material_id=material_id,
                supplier_id=supplier_id,
                site_id=item.matched_site_id,
                unit_price=item.unit_price,
                currency=item.currency,
                unit_of_measure=item.unit_of_measure,
                effective_from=item.effective_from,
                effective_to=item.effective_to,
            )
        )

    @staticmethod
    def _update_batch_status(batch: QuoteIngestionBatch) -> None:
        remaining = [item for item in batch.items if item.review_status != REJECTED]
        if remaining and all(item.review_status == COMMITTED for item in remaining):
            batch.status = "COMMITTED"
        elif any(item.review_status == NEEDS_REVIEW for item in batch.items):
            batch.status = "PARTIAL_REVIEW"
        else:
            batch.status = "PROCESSED"


def _require_active_entity(
    session: Session,
    model: type[RawMaterial] | type[Supplier] | type[Site],
    entity_id: int,
    entity_label: str,
) -> None:
    entity = session.get(model, entity_id)
    if entity is None or not entity.active:
        raise InvalidQuoteReviewError(
            f"The selected {entity_label} does not exist or is inactive."
        )


