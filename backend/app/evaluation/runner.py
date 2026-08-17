"""End-to-end eval orchestrator. Persists results to eval_runs/eval_metrics and prints a CSV table."""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from app.db.base import SessionLocal, init_db
from app.db import models
from app.retrieval.bm25_index import load_bm25_from_disk

from .extraction_eval import evaluate_extraction
from .feedback_eval import evaluate_feedback
from .generation_eval import evaluate_generation
from .ingestion_eval import evaluate_ingestion
from .retrieval_eval import evaluate_retrieval

logger = logging.getLogger(__name__)

GT_PATH = Path(__file__).resolve().parents[2] / "data" / "eval_set" / "ground_truth.json"


def _load_gt() -> dict[str, Any]:
    if GT_PATH.exists():
        return json.loads(GT_PATH.read_text())
    return {"documents": {}, "retrieval_queries": []}


async def _persist_run(stage: str, summary: dict[str, Any], metric_rows: list[dict[str, Any]]) -> str:
    async with SessionLocal() as session:
        run = models.EvalRun(stage=stage, dataset="default", summary=summary, finished_at=datetime.utcnow())
        session.add(run)
        await session.flush()
        for m in metric_rows:
            session.add(
                models.EvalMetric(
                    run_id=run.id,
                    stage=stage,
                    metric_name=m["name"],
                    value=float(m["value"]),
                    dims=m.get("dims", {}),
                )
            )
        await session.commit()
        return run.id


def _print_table(rows: list[tuple[str, str, float]]) -> None:
    print(f"{'STAGE':<14}{'METRIC':<28}VALUE")
    print("-" * 56)
    for stage, name, value in rows:
        print(f"{stage:<14}{name:<28}{value:.4f}")


async def run_full_eval() -> dict[str, Any]:
    await init_db()
    load_bm25_from_disk()
    gt = _load_gt()
    out: dict[str, Any] = {}
    rows: list[tuple[str, str, float]] = []

    async with SessionLocal() as session:
        ingestion = await evaluate_ingestion(session, gt)
        await _persist_run(
            "ingestion",
            ingestion,
            [
                {"name": "cer_mean", "value": ingestion.get("cer_mean") or 0.0},
                {"name": "cer_median", "value": ingestion.get("cer_median") or 0.0},
            ],
        )
        out["ingestion"] = ingestion
        rows.append(("ingestion", "cer_mean", ingestion.get("cer_mean") or 0.0))

        extraction = await evaluate_extraction(session, gt)
        ex_metrics: list[dict[str, Any]] = []
        for k in ("parties", "dates", "monetary_amounts"):
            v = extraction["summary"].get(k, {})
            ex_metrics.append({"name": f"{k}_f1", "value": v.get("f1", 0.0)})
            ex_metrics.append({"name": f"{k}_precision", "value": v.get("precision", 0.0)})
            ex_metrics.append({"name": f"{k}_recall", "value": v.get("recall", 0.0)})
            rows.append(("extraction", f"{k}_f1", v.get("f1", 0.0)))
        ex_metrics.append({"name": "doc_type_acc", "value": extraction["summary"].get("doc_type", {}).get("accuracy", 0.0)})
        rows.append(("extraction", "doc_type_acc", extraction["summary"].get("doc_type", {}).get("accuracy", 0.0)))
        await _persist_run("extraction", extraction, ex_metrics)
        out["extraction"] = extraction

        retrieval = await evaluate_retrieval(gt)
        ret_metrics = []
        for k in ("P@5", "R@10", "MRR", "NDCG@10"):
            v = retrieval["summary"].get(k, 0.0)
            ret_metrics.append({"name": k, "value": v})
            rows.append(("retrieval", k, v))
        await _persist_run("retrieval", retrieval, ret_metrics)
        out["retrieval"] = retrieval

        generation = await evaluate_generation(session)
        g = generation.get("summary", {})
        await _persist_run(
            "generation",
            generation,
            [
                {"name": "groundedness_mean", "value": g.get("groundedness_mean", 0.0)},
                {"name": "structure_completeness_mean", "value": g.get("structure_completeness_mean", 0.0)},
                {"name": "citation_density_mean", "value": g.get("citation_density_mean", 0.0)},
                {"name": "latency_ms_mean", "value": g.get("latency_ms_mean", 0.0)},
            ],
        )
        out["generation"] = generation
        rows.append(("generation", "groundedness_mean", g.get("groundedness_mean", 0.0)))
        rows.append(("generation", "structure_completeness", g.get("structure_completeness_mean", 0.0)))

        feedback = await evaluate_feedback(session)
        f = feedback.get("summary", {})
        await _persist_run(
            "feedback",
            feedback,
            [
                {"name": "edit_distance_mean", "value": f.get("edit_distance_mean", 0.0)},
                {"name": "rules_active", "value": float(f.get("rules_active", 0))},
                {"name": "rule_activation_rate", "value": f.get("rule_activation_rate", 0.0)},
            ],
        )
        out["feedback"] = feedback
        rows.append(("feedback", "edit_distance_mean", f.get("edit_distance_mean", 0.0)))
        rows.append(("feedback", "rules_active", float(f.get("rules_active", 0))))

    _print_table(rows)
    return out


if __name__ == "__main__":
    asyncio.run(run_full_eval())
