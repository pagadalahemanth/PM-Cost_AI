# Synthetic Supplier Quotation Ingestion SOP

Version 1.0; fictional training material for the PM-Cost_AI demonstration.

## Extraction and matching

Quote extraction returns structured lines and does not infer a missing price,
currency, unit, supplier, or effective date. Catalog matching combines
pgvector cosine similarity (0.65 weight) and pg_trgm lexical similarity (0.35
weight), with a capped exact-code boost. The auto-match score threshold is
0.85. A top-candidate margin below 0.05 is treated as ambiguous and prevents
automatic routing.

## Human review and commit

An item with an ambiguous raw-material, supplier, or requested site match stays
in `NEEDS_REVIEW`. Reviewers can approve with corrected catalog identifiers or
reject an item. Only `AUTO_MATCHED` and explicitly `APPROVED` items are eligible
to create a `raw_material_price` row.

## Effective dates and privacy

Price intervals are half-open and overlapping conflicts are rejected; an
eligible prior open-ended interval may be closed at the incoming start date.
This project uses fictional examples only. Quote text is stored in the
ingestion batch and sent to the configured AI provider for extraction, so
real supplier documents or confidential information must not be used.
