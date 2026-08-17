from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class PlaybookRuleOut(BaseModel):
    id: str
    rule_type: str
    pattern: str
    instruction: str
    scope: dict[str, Any]
    examples: list[Any] = []
    support_count: int
    confidence: float
    enabled: bool
    last_used_at: datetime | None = None
    created_at: datetime

    class Config:
        from_attributes = True


class PlaybookRulePatch(BaseModel):
    enabled: bool | None = None
