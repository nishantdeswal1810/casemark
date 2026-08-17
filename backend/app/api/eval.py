from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import db_dep
from app.evaluation.runner import run_full_eval

router = APIRouter(prefix="/eval", tags=["eval"])


@router.post("/run")
async def trigger_eval(background: BackgroundTasks, _: AsyncSession = Depends(db_dep)):
    """Kick off the eval suite in the background. Returns immediately; results land in eval_runs/eval_metrics."""
    background.add_task(run_full_eval)
    return {"status": "started"}
