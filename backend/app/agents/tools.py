"""Tools the planner/executor can call during section research."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import models
from app.retrieval import hybrid_search


async def tool_hybrid_search(query: str, *, doc_ids: list[str] | None = None, k: int | None = None
                             ) -> list[dict[str, Any]]:
    return await hybrid_search(query, k=k, doc_ids=doc_ids)


async def tool_get_structured_field(session: AsyncSession, doc_id: str, field: str) -> Any:
    stmt = select(models.ExtractedField).where(
        models.ExtractedField.doc_id == doc_id, models.ExtractedField.field_name == field
    )
    row = (await session.execute(stmt)).scalars().first()
    return row.value if row else None


async def tool_get_document_metadata(session: AsyncSession, doc_id: str) -> dict[str, Any]:
    doc = await session.get(models.Document, doc_id)
    if not doc:
        return {}
    return {
        "id": doc.id,
        "filename": doc.filename,
        "doc_type": doc.doc_type,
        "page_count": doc.page_count,
        "low_conf_pages": doc.low_conf_pages,
    }
