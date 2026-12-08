"""Health check route."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from pkg_cost_ai.api.dependencies import get_session_factory

router = APIRouter()


@router.get("/health")
def health_check(
    session_factory: sessionmaker[Session] = Depends(get_session_factory),
) -> dict[str, str]:
    try:
        with session_factory.begin() as session:
            session.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=503,
            detail="Database is unavailable.",
        ) from error
    return {"status": "ok", "database": "connected"}
