"""Select applicable rules + nearest few-shots for a given drafting context."""
from __future__ import annotations

import math
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import models
from app.llm import get_embedder

logger = logging.getLogger(__name__)


async def gather_applicable_rules(
    *, session: AsyncSession, draft_type: str, section: str | None, doc_type: str | None = None
) -> list[models.PlaybookRule]:
    """Return all enabled rules whose scope matches + that clear the confidence threshold."""
    stmt = select(models.PlaybookRule).where(models.PlaybookRule.enabled.is_(True))
    rules = (await session.execute(stmt)).scalars().all()
    out: list[models.PlaybookRule] = []
    for r in rules:
        scope = r.scope or {}
        if scope.get("draft_type") and scope["draft_type"] != draft_type:
            continue
        if scope.get("section") and section is not None and scope["section"] != section:
            continue
        if scope.get("doc_type") and doc_type is not None and scope["doc_type"] != doc_type:
            continue
        if (r.confidence or 0.0) < settings.playbook_min_confidence:
            continue
        out.append(r)
    return out


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(x * x for x in b)) or 1.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


async def gather_few_shots(
    *, session: AsyncSession, draft_type: str, section: str, query_text: str, k: int = 3
) -> list[models.FewShotExample]:
    """Return top-k few-shot examples by cosine similarity on edited text embedding.

    For sections with <= k examples we just return them all. Embedding is loaded from JSON;
    examples without a cached embedding are skipped so we don't make N extra calls on every draft.
    """
    stmt = select(models.FewShotExample).where(
        models.FewShotExample.draft_type == draft_type,
        models.FewShotExample.section == section,
    )
    rows = (await session.execute(stmt)).scalars().all()
    if not rows:
        return []
    if len(rows) <= k:
        return rows

    try:
        q_emb = await get_embedder().embed_one(query_text, task="RETRIEVAL_QUERY")
    except Exception as exc:  # noqa: BLE001
        logger.warning("few-shot query embed failed: %s — returning most recent examples", exc)
        rows.sort(key=lambda r: r.created_at, reverse=True)
        return rows[:k]

    scored = [(r, _cosine(q_emb, r.embedding or [])) for r in rows]
    scored.sort(key=lambda t: -t[1])
    return [r for r, _ in scored[:k]]
