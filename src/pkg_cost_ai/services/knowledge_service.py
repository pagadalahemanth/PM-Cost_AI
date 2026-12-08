"""Chunk, embed, synchronize, and search the synthetic knowledge corpus."""

import math
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from pkg_cost_ai.ai.ingestion import AIResponseError, EmbeddingClient
from pkg_cost_ai.core.config import AIConfigurationError
from pkg_cost_ai.domain.chunking import split_markdown_by_headings
from pkg_cost_ai.infrastructure.database.models.ingestion import (
    CATALOG_EMBEDDING_DIM,
)
from pkg_cost_ai.repositories.knowledge_repository import (
    KnowledgeChunkInput,
    KnowledgeRepository,
)

CATEGORY_BY_DOCUMENT = {
    "01_formula_specification": "FORMULA",
    "02_variance_and_approval_governance": "GOVERNANCE",
    "03_quotation_ingestion_sop": "SOP",
}


class KnowledgeService:
    """Keep vector-provider calls outside database transactions."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        embedding_client: EmbeddingClient,
        embedding_dim: int = CATALOG_EMBEDDING_DIM,
    ) -> None:
        if embedding_dim != CATALOG_EMBEDDING_DIM:
            raise AIConfigurationError(
                f"EMBEDDING_DIM must be {CATALOG_EMBEDDING_DIM} to match the "
                "knowledge_chunk schema."
            )
        self._session_factory = session_factory
        self._embedding_client = embedding_client
        self._embedding_dim = embedding_dim

    def sync_directory(self, docs_dir: Path) -> dict[str, int]:
        if not docs_dir.is_dir():
            raise FileNotFoundError(f"Knowledge directory not found: {docs_dir}.")

        documents: list[tuple[str, str, str, str, list[tuple[str, str]]]] = []
        all_chunks: list[tuple[str, str]] = []
        for path in sorted(docs_dir.glob("*.md")):
            category = CATEGORY_BY_DOCUMENT.get(path.stem)
            if category is None:
                raise ValueError(
                    f"Unsupported synthetic knowledge document: {path.name}."
                )
            content = path.read_text(encoding="utf-8")
            chunks = split_markdown_by_headings(content)
            if not chunks:
                raise ValueError(f"Knowledge document {path.name} is empty.")
            title = _document_title(path.stem, content)
            doc_code = path.stem.upper().replace("-", "_")
            documents.append((doc_code, title, category, content, chunks))
            all_chunks.extend(chunks)

        if not documents:
            return {"documents_synced": 0, "chunks_synced": 0}

        vectors = self._embed([chunk_text for _, chunk_text in all_chunks])
        chunk_cursor = 0
        with self._session_factory.begin() as session:
            repository = KnowledgeRepository(session)
            for doc_code, title, category, content, document_chunks in documents:
                chunk_count = len(document_chunks)
                chunk_inputs = [
                    KnowledgeChunkInput(
                        section_heading=heading,
                        chunk_text=chunk_text,
                        embedding=vectors[chunk_cursor + index],
                    )
                    for index, (heading, chunk_text) in enumerate(document_chunks)
                ]
                chunk_cursor += chunk_count
                repository.upsert_document_with_chunks(
                    doc_code=doc_code,
                    title=title,
                    category=category,
                    version="1.0",
                    content_markdown=content,
                    chunks=chunk_inputs,
                )
        return {
            "documents_synced": len(documents),
            "chunks_synced": len(all_chunks),
        }

    def search(
        self,
        query_text: str,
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
        vectors = self._embed([query_text])
        with self._session_factory.begin() as session:
            if session.get_bind().dialect.name == "postgresql":
                session.execute(text("SET TRANSACTION READ ONLY"))
            return KnowledgeRepository(session).hybrid_search(
                query_text=query_text,
                query_embedding=vectors[0],
                top_k=top_k,
                category=category,
            )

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


def _document_title(doc_code: str, content: str) -> str:
    for line in content.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
            if title:
                return title[:200]
    return doc_code.replace("_", " ").title()[:200]
