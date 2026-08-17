"""Ingestion eval: character error rate, method distribution, per-page latency."""
from __future__ import annotations

from collections import Counter
from statistics import mean, median
from typing import Any

from rapidfuzz.distance import Levenshtein
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import models


def cer(reference: str, hypothesis: str) -> float:
    if not reference:
        return 0.0 if not hypothesis else 1.0
    return Levenshtein.distance(reference, hypothesis) / max(len(reference), 1)


async def evaluate_ingestion(session: AsyncSession, ground_truth: dict[str, Any]) -> dict[str, Any]:
    """ground_truth: { filename: {"text": full_doc_text, ...}, ... }"""
    docs = (await session.execute(select(models.Document))).scalars().all()
    gt_by_filename = {k: v for k, v in (ground_truth.get("documents") or {}).items()}
    cers: list[float] = []
    per_doc: list[dict[str, Any]] = []
    methods: Counter[str] = Counter()

    for doc in docs:
        pages = (
            await session.execute(
                select(models.Page).where(models.Page.doc_id == doc.id).order_by(models.Page.page_no)
            )
        ).scalars().all()
        full = "\n".join(p.text for p in pages)
        for p in pages:
            methods[p.source_method] += 1
        gt = gt_by_filename.get(doc.filename)
        if not gt:
            continue
        c = cer(gt.get("text", ""), full)
        cers.append(c)
        per_doc.append({"filename": doc.filename, "cer": c, "page_count": len(pages)})

    latency_events = (
        await session.execute(
            select(models.StageEvent).where(
                models.StageEvent.stage.in_(["extracting", "extracting_fields", "chunking", "indexing"]),
                models.StageEvent.status == "end",
            )
        )
    ).scalars().all()
    by_stage: dict[str, list[float]] = {}
    for e in latency_events:
        by_stage.setdefault(e.stage, []).append(float(e.duration_ms))

    return {
        "cer_mean": float(mean(cers)) if cers else None,
        "cer_median": float(median(cers)) if cers else None,
        "per_doc": per_doc,
        "method_distribution": dict(methods),
        "stage_latency_ms": {k: {"mean": float(mean(v)), "median": float(median(v))} for k, v in by_stage.items()},
    }
