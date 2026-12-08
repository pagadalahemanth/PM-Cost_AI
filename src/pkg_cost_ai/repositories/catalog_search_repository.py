"""Persistence and hybrid retrieval for master-data catalog embeddings."""

import re
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import desc, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from pkg_cost_ai.domain.entity_resolution import (
    EXACT_CODE_BOOST,
    MatchCandidate,
    compute_hybrid_score,
)
from pkg_cost_ai.infrastructure.database.models import (
    CatalogEmbedding,
    RawMaterial,
    Site,
    Supplier,
)

ENTITY_TYPES = ("RAW_MATERIAL", "SUPPLIER", "SITE")


@dataclass(frozen=True)
class CatalogEntry:
    entity_type: str
    entity_id: int
    entity_code: str
    canonical_text: str


class CatalogSearchRepository:
    """Load active catalog entries, upsert vectors, and retrieve candidates."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def load_active_catalog_entries(self) -> list[CatalogEntry]:
        entries: list[CatalogEntry] = []
        raw_materials = self._session.execute(
            select(
                RawMaterial.id,
                RawMaterial.material_code,
                RawMaterial.name,
                RawMaterial.category,
                RawMaterial.base_uom,
            ).where(RawMaterial.active.is_(True))
        )
        entries.extend(
            CatalogEntry(
                entity_type="RAW_MATERIAL",
                entity_id=row.id,
                entity_code=row.material_code,
                canonical_text=(
                    f"{row.material_code} {row.name} {row.category} {row.base_uom}"
                )[:300],
            )
            for row in raw_materials
        )

        suppliers = self._session.execute(
            select(Supplier.id, Supplier.supplier_code, Supplier.display_name).where(
                Supplier.active.is_(True)
            )
        )
        entries.extend(
            CatalogEntry(
                entity_type="SUPPLIER",
                entity_id=row.id,
                entity_code=row.supplier_code,
                canonical_text=f"{row.supplier_code} {row.display_name}"[:300],
            )
            for row in suppliers
        )

        sites = self._session.execute(
            select(Site.id, Site.site_code, Site.name).where(Site.active.is_(True))
        )
        entries.extend(
            CatalogEntry(
                entity_type="SITE",
                entity_id=row.id,
                entity_code=row.site_code,
                canonical_text=f"{row.site_code} {row.name}"[:300],
            )
            for row in sites
        )
        return entries

    def replace_catalog_embeddings(
        self,
        entity_type: str,
        entries: list[dict[str, object]],
    ) -> int:
        if entity_type not in ENTITY_TYPES:
            raise ValueError(f"Unsupported catalog entity type: {entity_type}.")

        entity_ids = [int(entry["entity_id"]) for entry in entries]
        if entries:
            statement = insert(CatalogEmbedding).values(
                [
                    {
                        **entry,
                        "entity_type": entity_type,
                    }
                    for entry in entries
                ]
            )
            statement = statement.on_conflict_do_update(
                index_elements=[
                    CatalogEmbedding.entity_type,
                    CatalogEmbedding.entity_id,
                ],
                set_={
                    "entity_code": statement.excluded.entity_code,
                    "canonical_text": statement.excluded.canonical_text,
                    "embedding": statement.excluded.embedding,
                    "updated_at": func.now(),
                },
            )
            self._session.execute(statement)

        stale = delete(CatalogEmbedding).where(
            CatalogEmbedding.entity_type == entity_type
        )
        if entity_ids:
            stale = stale.where(CatalogEmbedding.entity_id.not_in(entity_ids))
        self._session.execute(stale)
        return len(entries)

    def hybrid_search(
        self,
        entity_type: str,
        query_text: str,
        query_embedding: list[float],
        top_k: int = 5,
    ) -> list[MatchCandidate]:
        if entity_type not in ENTITY_TYPES:
            raise ValueError(f"Unsupported catalog entity type: {entity_type}.")
        if not query_text.strip():
            raise ValueError("Catalog search text must not be blank.")
        if top_k < 1:
            raise ValueError("top_k must be at least one.")

        distance = CatalogEmbedding.embedding.cosine_distance(
            query_embedding
        ).label("distance")
        lexical = func.similarity(
            CatalogEmbedding.canonical_text,
            query_text,
        ).label("lexical_score")
        base_query = select(
            CatalogEmbedding.entity_id,
            CatalogEmbedding.entity_code,
            CatalogEmbedding.canonical_text,
            distance,
            lexical,
        ).where(CatalogEmbedding.entity_type == entity_type)

        by_id: dict[int, tuple[str, str, float, float]] = {}
        vector_rows = self._session.execute(
            base_query.order_by(distance).limit(top_k)
        )
        for row in vector_rows:
            by_id[row.entity_id] = (
                row.entity_code,
                row.canonical_text,
                float(row.distance),
                float(row.lexical_score),
            )

        lexical_rows = self._session.execute(
            base_query.where(
                CatalogEmbedding.canonical_text.op("%")(query_text)
            )
            .order_by(desc(lexical))
            .limit(top_k)
        )
        for row in lexical_rows:
            by_id[row.entity_id] = (
                row.entity_code,
                row.canonical_text,
                float(row.distance),
                float(row.lexical_score),
            )

        candidates: list[MatchCandidate] = []
        for entity_id, (
            entity_code,
            canonical_text,
            cosine_distance,
            lexical_value,
        ) in by_id.items():
            vector_score = Decimal(str(max(0.0, min(1.0, 1 - cosine_distance))))
            lexical_score = Decimal(str(max(0.0, min(1.0, lexical_value))))
            exact_code_match = _contains_exact_code(query_text, entity_code)
            combined_score = compute_hybrid_score(
                vector_score,
                lexical_score,
                exact_code_match,
            )
            unboosted_score = compute_hybrid_score(
                vector_score,
                lexical_score,
            )
            candidates.append(
                MatchCandidate(
                    entity_type=entity_type,
                    entity_id=entity_id,
                    entity_code=entity_code,
                    canonical_text=canonical_text,
                    vector_score=vector_score,
                    lexical_score=lexical_score,
                    exact_code_match=exact_code_match,
                    exact_code_boost=(
                        min(EXACT_CODE_BOOST, combined_score - unboosted_score)
                        if exact_code_match
                        else Decimal("0.0000")
                    ),
                    combined_score=combined_score,
                )
            )
        ordered_candidates = sorted(
            candidates,
            key=lambda candidate: (
                -candidate.combined_score,
                candidate.entity_code.casefold(),
                candidate.entity_id,
            ),
        )
        return ordered_candidates[:top_k]


def _contains_exact_code(query_text: str, entity_code: str) -> bool:
    pattern = (
        r"(?<![A-Za-z0-9])"
        + re.escape(entity_code)
        + r"(?![A-Za-z0-9])"
    )
    return re.search(pattern, query_text, flags=re.IGNORECASE) is not None
