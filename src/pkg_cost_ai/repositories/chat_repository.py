"""Persistence helpers for multi-turn copilot conversations."""

from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from pkg_cost_ai.domain.exceptions import DomainError
from pkg_cost_ai.infrastructure.database.models import ChatMessage, ChatSession


class ChatRepository:
    """Create conversation identities and persist ordered chat messages."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_or_create_session(
        self,
        session_uuid: str | None,
        title: str = "Costing Copilot Session",
    ) -> ChatSession:
        normalized_uuid = (
            str(UUID(session_uuid)) if session_uuid is not None else str(uuid4())
        )
        statement = (
            insert(ChatSession)
            .values(session_uuid=normalized_uuid, title=title)
            .on_conflict_do_nothing(index_elements=[ChatSession.session_uuid])
            .returning(ChatSession.id)
        )
        session_id = self._session.scalar(statement)
        if session_id is not None:
            created = self._session.get(ChatSession, session_id)
            if created is None:
                raise RuntimeError("The new chat session could not be reloaded.")
            return created

        existing = self.get_session_by_uuid(normalized_uuid)
        if existing is None:
            raise RuntimeError("The chat session upsert returned no session.")
        return existing

    def get_session_by_uuid(self, session_uuid: str) -> ChatSession | None:
        normalized_uuid = str(UUID(session_uuid))
        return self._session.scalar(
            select(ChatSession).where(
                ChatSession.session_uuid == normalized_uuid
            )
        )

    def list_recent_messages(
        self,
        session_id: int,
        limit: int = 10,
    ) -> list[ChatMessage]:
        if limit < 1:
            raise ValueError("limit must be at least one.")
        newest_first = list(
            self._session.scalars(
                select(ChatMessage)
                .where(ChatMessage.session_id == session_id)
                .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
                .limit(limit)
            )
        )
        return list(reversed(newest_first))

    def list_messages(self, session_id: int) -> list[ChatMessage]:
        return list(
            self._session.scalars(
                select(ChatMessage)
                .where(ChatMessage.session_id == session_id)
                .order_by(ChatMessage.created_at, ChatMessage.id)
            )
        )

    def append_message(
        self,
        session_id: int,
        role: str,
        content: str,
        structured_payload: dict[str, Any] | None = None,
        tool_calls_json: list[dict[str, Any]] | None = None,
    ) -> ChatMessage:
        if role not in {"user", "assistant"}:
            raise DomainError("Chat message role must be user or assistant.")
        if not content.strip():
            raise DomainError("Chat message content must not be blank.")
        message = ChatMessage(
            session_id=session_id,
            role=role,
            content=content,
            structured_payload=structured_payload,
            tool_calls_json=tool_calls_json,
        )
        self._session.add(message)
        self._session.flush()
        return message
