"""
FastAPI dependency injection tanımları.
"""
from __future__ import annotations

from typing import AsyncGenerator

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.storage.db import db_session


async def get_db(session: AsyncSession = Depends(db_session)) -> AsyncGenerator[AsyncSession, None]:
    """DB session dependency."""
    yield session
