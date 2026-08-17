"""Generation eval: groundedness, citation precision, structure completeness."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import models
from app.schemas.drafts import MEMO_SECTIONS


async def evaluate_generation(session: AsyncSession) -> dict[str, Any]:
    versions = (
        await session.execute(
            select(models.DraftVersion).where(models.DraftVersion.generated_by == "agent")
            .order_by(models.DraftVersion.created_at.desc()).limit(20)
        )
    ).scalars().all()
    if not versions:
        return {"summary": {}, "per_version": []}

    g_sum = c_sum = s_sum = lat_sum = 0.0
    per: list[dict[str, Any]] = []
    n = 0
    for v in versions:
        metrics = v.metrics or {}
        sections = v.sections or []
        # Structure completeness
        names = {s.get("name") for s in sections}
        structure = sum(1 for s in MEMO_SECTIONS if s in names) / max(len(MEMO_SECTIONS), 1)
        # Groundedness from drafter
        grounded = float(metrics.get("groundedness", 1.0))
        # Citation density per section
        cite_density = (
            sum(len(s.get("citations") or []) for s in sections) / max(len(sections), 1)
        )
        latency = float(metrics.get("e2e_ms", metrics.get("duration_ms", 0.0)))

        per.append(
            {
                "draft_id": v.draft_id,
                "version_no": v.version_no,
                "groundedness": grounded,
                "citation_density": cite_density,
                "structure_completeness": structure,
                "audit_drops": metrics.get("total_audit_drops", 0),
                "latency_ms": latency,
            }
        )
        g_sum += grounded
        c_sum += cite_density
        s_sum += structure
        lat_sum += latency
        n += 1

    return {
        "summary": {
            "groundedness_mean": g_sum / n,
            "citation_density_mean": c_sum / n,
            "structure_completeness_mean": s_sum / n,
            "latency_ms_mean": lat_sum / n,
            "n": n,
        },
        "per_version": per,
    }
