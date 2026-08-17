from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_session
from app.llm import get_embedder, get_llm


async def db_dep() -> AsyncIterator[AsyncSession]:
    async for s in get_session():
        yield s


DbDep = Depends(db_dep)


def llm_dep():
    return get_llm()


def embed_dep():
    return get_embedder()
