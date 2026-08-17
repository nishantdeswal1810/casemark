from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class EvalMetricOut(BaseModel):
    stage: str
    metric_name: str
    value: float
    dims: dict[str, Any] = {}
    created_at: datetime

    class Config:
        from_attributes = True


class EvalRunOut(BaseModel):
    id: str
    stage: str
    dataset: str
    started_at: datetime
    finished_at: datetime | None = None
    summary: dict[str, Any] = {}
    metrics: list[EvalMetricOut] = []

    class Config:
        from_attributes = True
