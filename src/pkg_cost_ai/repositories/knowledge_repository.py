"""Persistence and hybrid retrieval for synthetic knowledge documents."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import desc, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from pkg_cost_ai.domain.exceptions import DomainError
from pkg_cost_ai.infrastructure.database.models import (
    KnowledgeChunk,
    KnowledgeDocument,
)

VECTOR_WEIGHT = Decimal("0.65")
LEXICAL_WEIGHT = Decimal("0.35")


@dataclass(frozen=True)
class KnowledgeChunkInput:
    section_heading: str
    chunk_text: str
    embedding: list[float]


class KnowledgeRepository:
    """Upsert versioned knowledge chunks and retrieve relevant evidence."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def upsert_document_with_chunks(
        self,
        doc_code: str,
        title: str,
        category: str,
        version: str,
        content_markdown: str,
        chunks: list[KnowledgeChunkInput],
    ) -> int:
        if not chunks:
            raise DomainError("A knowledge document must have at least one chunk.")

        statement = insert(KnowledgeDocument).values(
            doc_code=doc_code,
            title=title,
            category=category,
            version=version,
            content_markdown=content_markdown,
            active=True,
        )
        statement = statement.on_conflict_do_update(
            index_elements=[KnowledgeDocument.doc_code],
            set_={
                "title": statement.excluded.title,
                "category": statement.excluded.category,
                "version": statement.excluded.version,
                "content_markdown": statement.excluded.content_markdown,
                "active": True,
            },
        ).returning(KnowledgeDocument.id)
        document_id = self._session.scalar(statement)
        if document_id is None:
            raise RuntimeError("The knowledge document upsert returned no ID.")

        self._session.execute(
            delete(KnowledgeChunk).where(
                KnowledgeChunk.document_id == document_id
            )
        )
        self._session.add_all(
            [
                KnowledgeChunk(
                    document_id=document_id,
                    chunk_index=index,
                    section_heading=chunk.section_heading,
                    chunk_text=chunk.chunk_text,
                    embedding=chunk.embedding,
                )
                for index, chunk in enumerate(chunks)
            ]
        )
        self._session.flush()
        return document_id

    def hybrid_search(
        self,
        query_text: str,
        query_embedding: list[float],
        top_k: int = 3,
        category: str | None = None,
    ) -> list[dict[str, str]]:
        if not query_text.strip():
            raise ValueError("Knowledge search text must not be blank.")
        if top_k < 1:
            raise ValueError("top_k must be at least one.")
        if category is not None and category not in {
            "FORMULA",
            "GOVERNANCE",
            "SOP",
        }:
            raise ValueError(f"Unsupported knowledge category: {category}.")

        distance = KnowledgeChunk.embedding.cosine_distance(
            query_embedding
        ).label("distance")
        lexical = func.similarity(
            KnowledgeChunk.chunk_text,
            query_text,
        ).label("lexical_score")
        base_query = (
            select(
                KnowledgeChunk.id.label("chunk_id"),
                KnowledgeDocument.doc_code,
                KnowledgeDocument.title,
                KnowledgeDocument.category,
                KnowledgeChunk.section_heading,
                KnowledgeChunk.chunk_text,
                distance,
                lexical,
            )
            .join(
                KnowledgeDocument,
                KnowledgeDocument.id == KnowledgeChunk.document_id,
            )
            .where(KnowledgeDocument.active.is_(True))
        )
        if category is not None:
            base_query = base_query.where(KnowledgeDocument.category == category)

        candidates: dict[int, tuple[str, str, str, str, str, float, float]] = {}
        vector_rows = self._session.execute(
            base_query.order_by(distance).limit(top_k)
        )
        for row in vector_rows:
            candidates[row.chunk_id] = (
                row.doc_code,
                row.title,
                row.category,
                row.section_heading,
                row.chunk_text,
                float(row.distance),
                float(row.lexical_score),
            )
        lexical_rows = self._session.execute(
            base_query.where(KnowledgeChunk.chunk_text.op("%")(query_text))
            .order_by(desc(lexical))
            .limit(top_k)
        )
        for row in lexical_rows:
            candidates[row.chunk_id] = (
                row.doc_code,
                row.title,
                row.category,
                row.section_heading,
                row.chunk_text,
                float(row.distance),
                float(row.lexical_score),
            )

        ranked: list[tuple[Decimal, int, dict[str, str]]] = []
        for chunk_id, (
            doc_code,
            title,
            doc_category,
            section_heading,
            chunk_text,
            cosine_distance,
            lexical_value,
        ) in candidates.items():
            vector_score = Decimal(str(max(0.0, min(1.0, 1 - cosine_distance))))
            lexical_score = Decimal(str(max(0.0, min(1.0, lexical_value))))
            score = (
                VECTOR_WEIGHT * vector_score + LEXICAL_WEIGHT * lexical_score
            ).quantize(
                Decimal("0.0001"),
                rounding=ROUND_HALF_UP,
            )
            ranked.append(
                (
                    score,
                    chunk_id,
                    {
                        "doc_code": doc_code,
                        "title": title,
                        "category": doc_category,
                        "section_heading": section_heading,
                        "chunk_text": chunk_text,
                        "score": str(score),
                    },
                )
            )
        ranked.sort(key=lambda result: (-result[0], result[1]))
        return [result[2] for result in ranked[:top_k]]
