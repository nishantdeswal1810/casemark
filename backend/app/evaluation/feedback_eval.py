"""Feedback-loop eval: edit-distance trend, % unchanged sections, active rules, activation rate."""
from __future__ import annotations

from statistics import mean
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import models


async def evaluate_feedback(session: AsyncSession) -> dict[str, Any]:
    edits = (
        await session.execute(select(models.Edit).order_by(models.Edit.classified_at.asc()))
    ).scalars().all()
    rules = (await session.execute(select(models.PlaybookRule))).scalars().all()

    distances = [e.edit_distance for e in edits]
    by_type: dict[str, int] = {}
    for e in edits:
        by_type[e.edit_type] = by_type.get(e.edit_type, 0) + 1

    # Rolling 5-submission mean
    window = 5
    rolling: list[float] = []
    for i in range(len(distances)):
        chunk = distances[max(0, i - window + 1) : i + 1]
        rolling.append(float(mean(chunk)) if chunk else 0.0)

    active_rules = [r for r in rules if r.enabled and (r.confidence or 0.0) >= 0.5]
    used = [r for r in active_rules if r.last_used_at is not None]
    activation_rate = (len(used) / len(active_rules)) if active_rules else 0.0

    return {
        "summary": {
            "total_edits": len(edits),
            "edit_distance_mean": float(mean(distances)) if distances else 0.0,
            "edit_distance_rolling_last": rolling[-1] if rolling else 0.0,
            "edits_by_type": by_type,
            "rules_total": len(rules),
            "rules_active": len(active_rules),
            "rule_activation_rate": activation_rate,
        },
        "trend": rolling,
    }
