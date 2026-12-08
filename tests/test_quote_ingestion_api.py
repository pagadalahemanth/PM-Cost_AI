from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi.testclient import TestClient

from pkg_cost_ai.api.app import create_app
from pkg_cost_ai.api.dependencies import get_quote_ingestion_service


def batch_snapshot() -> dict:
    return {
        "id": 41,
        "source_name": "synthetic-quote.txt",
        "status": "PARTIAL_REVIEW",
        "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "items": [
            {
                "id": 72,
                "batch_id": 41,
                "line_number": 1,
                "extracted_material_text": "RM-SYN-001 resin",
                "extracted_supplier_text": "SUP-SYN-001",
                "extracted_site_text": None,
                "unit_price": Decimal("12.3400"),
                "currency": "INR",
                "unit_of_measure": "KG",
                "effective_from": date(2026, 1, 1),
                "effective_to": None,
                "matched_raw_material_id": 1,
                "matched_supplier_id": 2,
                "matched_site_id": None,
                "confidence_score": Decimal("0.8100"),
                "candidates_json": {"raw_material": [], "supplier": [], "site": []},
                "review_status": "NEEDS_REVIEW",
                "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
            }
        ],
    }


class FakeIngestionService:
    def __init__(self) -> None:
        self.review_arguments = None
        self.ingest_arguments = None

    def sync_catalog_embeddings(self) -> int:
        return 3

    def ingest_quote(self, source_name: str, raw_text: str) -> dict:
        self.ingest_arguments = source_name, raw_text
        return batch_snapshot()

    def get_batch(self, batch_id: int) -> dict:
        if batch_id != 41:
            raise LookupError(f"Quote ingestion batch {batch_id} was not found.")
        return batch_snapshot()

    def review_item(
        self,
        item_id: int,
        matched_raw_material_id: int | None,
        matched_supplier_id: int | None,
        matched_site_id: int | None,
        approve: bool,
    ) -> dict:
        self.review_arguments = (
            item_id,
            matched_raw_material_id,
            matched_supplier_id,
            matched_site_id,
            approve,
        )
        item = batch_snapshot()["items"][0]
        item["review_status"] = "APPROVED" if approve else "REJECTED"
        return item

    def commit_batch(self, batch_id: int) -> dict:
        return {
            "batch_id": batch_id,
            "status": "COMMITTED",
            "committed_item_ids": [72],
        }


def test_quote_ingestion_review_and_commit_routes():
    service = FakeIngestionService()
    app = create_app()
    app.dependency_overrides[get_quote_ingestion_service] = lambda: service
    client = TestClient(app)
    try:
        sync = client.post("/api/v1/ingestion/catalog/sync")
        ingest = client.post(
            "/api/v1/ingestion/quotes",
            json={
                "source_name": "synthetic-quote.txt",
                "raw_text": "Fictional supplier quotation",
            },
        )
        batch = client.get("/api/v1/ingestion/batches/41")
        review = client.post(
            "/api/v1/ingestion/items/72/review",
            json={
                "matched_raw_material_id": 1,
                "matched_supplier_id": 2,
                "approve": True,
            },
        )
        commit = client.post("/api/v1/ingestion/batches/41/commit")
        missing = client.get("/api/v1/ingestion/batches/999")

        assert sync.status_code == 200
        assert sync.json() == {"synced_count": 3}
        assert ingest.status_code == 200
        assert ingest.json()["items"][0]["review_status"] == "NEEDS_REVIEW"
        assert "raw_text" not in ingest.json()
        assert service.ingest_arguments == (
            "synthetic-quote.txt",
            "Fictional supplier quotation",
        )
        assert batch.status_code == 200
        assert review.status_code == 200
        assert review.json()["review_status"] == "APPROVED"
        assert service.review_arguments == (72, 1, 2, None, True)
        assert commit.status_code == 200
        assert commit.json()["committed_item_ids"] == [72]
        assert missing.status_code == 404
    finally:
        app.dependency_overrides.clear()
