"""Persist candidate rules into the playbook with support-count and confidence."""
from __future__ import annotations

import math
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import models

from .miner import CandidateRule


def _confidence_from_support(count: int) -> float:
    """sigmoid(count - min_support); >0.5 once min_support is reached."""
    return float(1.0 / (1.0 + math.exp(-(count - settings.playbook_min_support))))


async def _find_existing(session: AsyncSession, candidate: CandidateRule) -> models.PlaybookRule | None:
    stmt = select(models.PlaybookRule).where(
        models.PlaybookRule.rule_type == candidate.rule_type,
        models.PlaybookRule.pattern == candidate.pattern,
    )
    rows = (await session.execute(stmt)).scalars().all()
    for row in rows:
        if (row.scope or {}) == candidate.scope:
            return row
    return rows[0] if rows else None


async def upsert_rules(session: AsyncSession, candidates: list[CandidateRule]) -> list[models.PlaybookRule]:
    """Insert or bump-support each candidate rule. Returns the affected rows."""
    out: list[models.PlaybookRule] = []
    for cand in candidates:
        existing = await _find_existing(session, cand)
        if existing is None:
            row = models.PlaybookRule(
                rule_type=cand.rule_type,
                pattern=cand.pattern,
                instruction=cand.instruction,
                scope=cand.scope,
                examples=[cand.example],
                support_count=1,
                confidence=_confidence_from_support(1),
                enabled=True,
            )
            session.add(row)
            out.append(row)
        else:
            existing.support_count = (existing.support_count or 0) + 1
            existing.confidence = _confidence_from_support(existing.support_count)
            ex = list(existing.examples or [])
            ex.append(cand.example)
            existing.examples = ex[-5:]  # keep latest 5
            out.append(existing)
    await session.flush()
    return out


async def mark_rules_used(session: AsyncSession, rule_ids: list[str]) -> None:
    if not rule_ids:
        return
    stmt = select(models.PlaybookRule).where(models.PlaybookRule.id.in_(rule_ids))
    rows = (await session.execute(stmt)).scalars().all()
    now = datetime.utcnow()
    for r in rows:
        r.last_used_at = now
    await session.flush()
