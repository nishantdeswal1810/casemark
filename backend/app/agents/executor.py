"""Section-level researcher: runs a bounded loop of tool calls to gather evidence for one memo section."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings

from .planner import SectionPlan
from .tools import tool_get_structured_field, tool_hybrid_search

logger = logging.getLogger(__name__)


@dataclass
class SectionEvidence:
    section: str
    evidence: list[dict[str, Any]]  # ranked chunks (de-duped)
    structured: dict[str, Any]  # field_name -> value
    queries: list[str]


def _dedupe_evidence(items: list[dict[str, Any]], cap: int) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for it in items:
        cid = it.get("chunk_id")
        if not cid or cid in seen:
            continue
        seen.add(cid)
        out.append(it)
        if len(out) >= cap:
            break
    return out


async def run_section_research(
    *,
    session: AsyncSession,
    section_plan: SectionPlan,
    doc_ids: list[str],
    evidence_cap: int = 8,
) -> SectionEvidence:
    """Gather evidence for one memo section.

    Strategy: each sub-question runs a hybrid_search with `doc_ids` filter. Results are merged
    by rerank_score. `required_fields` are pulled directly from extracted_fields.
    Total tool calls capped at `settings.max_tool_calls_per_subq * len(sub_questions)`.
    """
    structured: dict[str, Any] = {}
    for f in section_plan.required_fields:
        if not doc_ids:
            continue
        # collect from all docs
        merged: list[Any] = []
        for did in doc_ids:
            v = await tool_get_structured_field(session, did, f)
            if v is None:
                continue
            if isinstance(v, list):
                merged.extend(v)
            else:
                merged.append(v)
        if merged:
            structured[f] = merged

    all_hits: list[dict[str, Any]] = []
    used_queries: list[str] = []
    max_calls = settings.max_tool_calls_per_subq
    for q in section_plan.sub_questions[:max_calls]:
        used_queries.append(q)
        try:
            hits = await tool_hybrid_search(q, doc_ids=doc_ids)
        except Exception as exc:  # noqa: BLE001
            logger.warning("hybrid_search failed for q=%r: %s", q, exc)
            hits = []
        all_hits.extend(hits)

    # Rank globally by rerank_score (or score fallback) and dedupe by chunk_id
    all_hits.sort(key=lambda h: -h.get("rerank_score", h.get("score", 0.0)))
    evidence = _dedupe_evidence(all_hits, cap=evidence_cap)
    return SectionEvidence(
        section=section_plan.section,
        evidence=evidence,
        structured=structured,
        queries=used_queries,
    )
