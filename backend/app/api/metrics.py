from __future__ import annotations

from collections import defaultdict
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import models
from app.deps import db_dep

router = APIRouter(prefix="/metrics", tags=["metrics"])


@router.get("/summary")
async def summary(session: AsyncSession = Depends(db_dep)) -> dict[str, Any]:
    """Cheap roll-up across stage_events and the latest eval run per stage. Used by the dashboard tiles."""
    events = (
        await session.execute(select(models.StageEvent).order_by(models.StageEvent.created_at.desc()).limit(2000))
    ).scalars().all()
    latencies: dict[str, list[float]] = defaultdict(list)
    counts: dict[str, int] = defaultdict(int)
    for e in events:
        if e.status == "end" and e.duration_ms:
            latencies[e.stage].append(float(e.duration_ms))
        counts[f"{e.stage}:{e.status}"] += 1

    runs = (
        await session.execute(select(models.EvalRun).order_by(models.EvalRun.started_at.desc()).limit(20))
    ).scalars().all()
    latest_run_summary = {r.stage: r.summary for r in runs}

    docs_total = (await session.execute(select(models.Document))).scalars().all()
    by_status: dict[str, int] = defaultdict(int)
    by_method: dict[str, int] = defaultdict(int)
    for d in docs_total:
        by_status[d.status] += 1
    pages = (await session.execute(select(models.Page))).scalars().all()
    for p in pages:
        by_method[p.source_method] += 1

    return {
        "documents": {"total": len(docs_total), "by_status": dict(by_status), "by_source_method": dict(by_method)},
        "stage_latency_p50_ms": {k: _pct(v, 50) for k, v in latencies.items()},
        "stage_latency_p95_ms": {k: _pct(v, 95) for k, v in latencies.items()},
        "stage_event_counts": dict(counts),
        "latest_eval_summary": latest_run_summary,
    }


@router.get("/edit-distance")
async def edit_distance_series(session: AsyncSession = Depends(db_dep)) -> dict[str, Any]:
    """Rolling normalised edit distance per submission — surfaces whether drafts get easier over time."""
    edits = (
        await session.execute(select(models.Edit).order_by(models.Edit.classified_at.asc()))
    ).scalars().all()
    series: list[dict[str, Any]] = []
    for i, e in enumerate(edits, start=1):
        series.append(
            {
                "n": i,
                "draft_id": e.draft_id,
                "section": e.section,
                "edit_type": e.edit_type,
                "edit_distance": e.edit_distance,
                "ts": e.classified_at.isoformat() if e.classified_at else None,
            }
        )
    return {"series": series}


@router.get("/runs")
async def list_runs(session: AsyncSession = Depends(db_dep)):
    rows = (
        await session.execute(select(models.EvalRun).order_by(models.EvalRun.started_at.desc()).limit(50))
    ).scalars().all()
    out = []
    for r in rows:
        metrics = (
            await session.execute(select(models.EvalMetric).where(models.EvalMetric.run_id == r.id))
        ).scalars().all()
        out.append(
            {
                "id": r.id,
                "stage": r.stage,
                "dataset": r.dataset,
                "started_at": r.started_at.isoformat(),
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
                "summary": r.summary,
                "metrics": [
                    {"stage": m.stage, "metric_name": m.metric_name, "value": m.value, "dims": m.dims}
                    for m in metrics
                ],
            }
        )
    return out


def _pct(values: list[float], pct: int) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = int(round((pct / 100.0) * (len(s) - 1)))
    return float(s[k])
