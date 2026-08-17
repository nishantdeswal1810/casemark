from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import models
from app.deps import db_dep
from app.schemas.playbook import PlaybookRuleOut, PlaybookRulePatch

router = APIRouter(prefix="/playbook", tags=["playbook"])


@router.get("", response_model=list[PlaybookRuleOut])
async def list_rules(session: AsyncSession = Depends(db_dep)):
    rows = (
        await session.execute(
            select(models.PlaybookRule).order_by(models.PlaybookRule.confidence.desc(),
                                                 models.PlaybookRule.support_count.desc())
        )
    ).scalars().all()
    return [PlaybookRuleOut.model_validate(r) for r in rows]


@router.patch("/{rule_id}", response_model=PlaybookRuleOut)
async def patch_rule(rule_id: str, payload: PlaybookRulePatch, session: AsyncSession = Depends(db_dep)):
    rule = await session.get(models.PlaybookRule, rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="rule not found")
    if payload.enabled is not None:
        rule.enabled = payload.enabled
    await session.commit()
    await session.refresh(rule)
    return PlaybookRuleOut.model_validate(rule)
