"""Draft endpoints: create (agentic), get, edit (feedback loop), evidence."""
from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db import models
from app.deps import db_dep
from app.feedback.classifier import classify_edits
from app.feedback.differ import compute_section_diffs
from app.feedback.miner import mine_patterns
from app.feedback.playbook import mark_rules_used, upsert_rules
from app.generation import generate_memo
from app.llm import get_embedder
from app.retrieval import hybrid_search
from app.schemas.drafts import (
    DraftCreate,
    DraftEditIn,
    DraftOut,
    DraftVersionOut,
    EvidenceItem,
    EvidenceOut,
    MemoSection,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/drafts", tags=["drafts"])


async def _load_doc_briefs(session: AsyncSession, doc_ids: list[str]) -> list[dict[str, Any]]:
    stmt = select(models.Document).where(models.Document.id.in_(doc_ids))
    docs = (await session.execute(stmt)).scalars().all()
    out: list[dict[str, Any]] = []
    for doc in docs:
        summary_row = (
            await session.execute(
                select(models.ExtractedField).where(
                    models.ExtractedField.doc_id == doc.id,
                    models.ExtractedField.field_name == "summary",
                )
            )
        ).scalars().first()
        out.append(
            {
                "id": doc.id,
                "filename": doc.filename,
                "doc_type": doc.doc_type,
                "page_count": doc.page_count,
                "summary": (summary_row.value if summary_row else "") or "",
            }
        )
    return out


@router.get("", response_model=list[DraftOut])
async def list_drafts(session: AsyncSession = Depends(db_dep)):
    """List all drafts (newest first), each with its current version expanded."""
    stmt = select(models.Draft).order_by(models.Draft.created_at.desc()).limit(100)
    drafts = (await session.execute(stmt)).scalars().all()
    out: list[DraftOut] = []
    for d in drafts:
        v = await session.get(models.DraftVersion, d.current_version_id) if d.current_version_id else None
        out.append(_draft_to_out(d, v))
    return out


@router.post("", response_model=DraftOut)
async def create_draft(payload: DraftCreate, session: AsyncSession = Depends(db_dep)):
    if not payload.doc_ids:
        raise HTTPException(status_code=400, detail="doc_ids required")
    if payload.draft_type != "memo":
        raise HTTPException(status_code=400, detail="only 'memo' draft_type is supported in this build")

    docs_stmt = select(models.Document).where(models.Document.id.in_(payload.doc_ids))
    docs = (await session.execute(docs_stmt)).scalars().all()
    if len(docs) != len(payload.doc_ids):
        raise HTTPException(status_code=404, detail="one or more documents not found")
    not_ready = [d.filename for d in docs if d.status != "done"]
    if not_ready:
        raise HTTPException(status_code=409, detail=f"documents not finished ingesting: {not_ready}")

    draft = models.Draft(draft_type=payload.draft_type, doc_ids=payload.doc_ids, title=payload.title)
    session.add(draft)
    await session.flush()

    doc_briefs = await _load_doc_briefs(session, payload.doc_ids)
    t0 = time.perf_counter()
    md, sections, citations, applied_rules, metrics = await generate_memo(
        session=session, draft=draft, doc_briefs=doc_briefs
    )
    metrics["e2e_ms"] = (time.perf_counter() - t0) * 1000

    version = models.DraftVersion(
        draft_id=draft.id,
        version_no=1,
        content_md=md,
        sections=[s.model_dump() for s in sections],
        citations=[c.model_dump() for c in citations],
        applied_rules=applied_rules,
        generated_by="agent",
        metrics=metrics,
    )
    session.add(version)
    await session.flush()
    draft.current_version_id = version.id
    await mark_rules_used(session, [r["id"] for r in applied_rules])
    await session.commit()
    return _draft_to_out(draft, version)


@router.get("/{draft_id}", response_model=DraftOut)
async def get_draft(draft_id: str, session: AsyncSession = Depends(db_dep)):
    draft = await _load_draft(session, draft_id)
    if draft.current_version_id is None:
        raise HTTPException(status_code=404, detail="draft has no current version")
    version = await session.get(models.DraftVersion, draft.current_version_id)
    return _draft_to_out(draft, version)


@router.put("/{draft_id}", response_model=DraftOut)
async def edit_draft(draft_id: str, payload: DraftEditIn, session: AsyncSession = Depends(db_dep)):
    """Operator submits an edited memo. We:
       1. Compute section-level diffs
       2. Classify each edit type
       3. Mine candidate playbook rules + few-shots
       4. Upsert rules (bump support_count, recompute confidence)
       5. Store the new version (generated_by='operator')
    """
    draft = await _load_draft(session, draft_id)
    if draft.current_version_id is None:
        raise HTTPException(status_code=404, detail="draft has no current version")

    prev = await session.get(models.DraftVersion, draft.current_version_id)
    if prev is None:
        raise HTTPException(status_code=404, detail="previous version missing")
    diffs = compute_section_diffs(prev.content_md, payload.content_md)
    classified = await classify_edits(diffs)

    doc_briefs = await _load_doc_briefs(session, draft.doc_ids or [])
    doc_type_hint = next((b.get("doc_type") for b in doc_briefs if b.get("doc_type")), None)

    candidate_rules, few_shot_payload = mine_patterns(
        draft_type=draft.draft_type, doc_type=doc_type_hint, classified=classified, diffs=diffs
    )
    rules = await upsert_rules(session, candidate_rules)

    # Embed and store few-shots so we can retrieve by similarity later
    embedder = get_embedder()
    if few_shot_payload:
        embeddings = await embedder.embed([f["edited"] for f in few_shot_payload], task="RETRIEVAL_DOCUMENT")
        for fp, emb in zip(few_shot_payload, embeddings):
            session.add(
                models.FewShotExample(
                    draft_type=fp["draft_type"],
                    section=fp["section"],
                    original=fp["original"],
                    edited=fp["edited"],
                    embedding=emb,
                )
            )

    # Persist each classified change as an Edit row for evaluation/inspection
    for d, (_, ce) in zip([x for x in diffs if x.changed], classified):
        session.add(
            models.Edit(
                draft_id=draft.id,
                from_version_id=prev.id,
                to_version_id="",  # set after we create the new version
                section=d.section,
                before=d.before,
                after=d.after,
                edit_type=ce.edit_type,
                rationale=ce.rationale,
                edit_distance=d.edit_distance,
            )
        )

    next_no = prev.version_no + 1
    new_version = models.DraftVersion(
        draft_id=draft.id,
        version_no=next_no,
        content_md=payload.content_md,
        sections=[s.model_dump() for s in (payload.sections or [])],
        citations=prev.citations,  # citations carried over; UI re-resolves on next regen
        applied_rules=prev.applied_rules,
        generated_by="operator",
        metrics={
            "edit_distance_by_section": {d.section: d.edit_distance for d in diffs},
            "edits_classified": [
                {"section": s, "edit_type": ce.edit_type, "rationale": ce.rationale} for s, ce in classified
            ],
            "rules_learned": [
                {"id": r.id, "rule_type": r.rule_type, "instruction": r.instruction, "support_count": r.support_count,
                 "confidence": r.confidence}
                for r in rules
            ],
        },
    )
    session.add(new_version)
    await session.flush()
    # backfill edits.to_version_id
    edits_stmt = select(models.Edit).where(
        models.Edit.draft_id == draft.id, models.Edit.to_version_id == ""
    )
    for e in (await session.execute(edits_stmt)).scalars().all():
        e.to_version_id = new_version.id

    draft.current_version_id = new_version.id
    await session.commit()
    return _draft_to_out(draft, new_version)


@router.get("/{draft_id}/evidence", response_model=EvidenceOut)
async def get_evidence(draft_id: str, q: str = "key facts and parties", session: AsyncSession = Depends(db_dep)):
    """Inspect what hybrid_search would return for an arbitrary query over the draft's documents."""
    draft = await session.get(models.Draft, draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="draft not found")
    hits = await hybrid_search(q, doc_ids=draft.doc_ids or [], rerank_k=12)
    filenames: dict[str, str] = {}
    if draft.doc_ids:
        rows = (
            await session.execute(select(models.Document).where(models.Document.id.in_(draft.doc_ids)))
        ).scalars().all()
        filenames = {d.id: d.filename for d in rows}
    items: list[EvidenceItem] = []
    for h in hits:
        meta = h.get("metadata") or {}
        items.append(
            EvidenceItem(
                chunk_id=h["chunk_id"],
                doc_id=meta.get("doc_id", ""),
                filename=filenames.get(meta.get("doc_id", ""), meta.get("filename", "")),
                page_no=int(meta.get("page_no") or 0),
                section_path=meta.get("section_path", ""),
                text=h["text"],
                source_method=meta.get("source_method", "pdf_text"),
                low_conf=bool(meta.get("low_conf", False)),
                relevance=float(h.get("rerank_score", h.get("score", 0.0))),
            )
        )
    return EvidenceOut(items=items)


async def _load_draft(session: AsyncSession, draft_id: str) -> models.Draft:
    stmt = (
        select(models.Draft)
        .options(selectinload(models.Draft.versions))
        .where(models.Draft.id == draft_id)
    )
    draft = (await session.execute(stmt)).scalars().first()
    if not draft:
        raise HTTPException(status_code=404, detail="draft not found")
    return draft


def _version_to_out(v: models.DraftVersion) -> DraftVersionOut:
    return DraftVersionOut(
        id=v.id,
        version_no=v.version_no,
        content_md=v.content_md,
        sections=[MemoSection.model_validate(s) for s in (v.sections or [])],
        applied_rules=v.applied_rules or [],
        metrics=v.metrics or {},
        generated_by=v.generated_by,
        created_at=v.created_at or datetime.utcnow(),
    )


def _draft_to_out(draft: models.Draft, version: models.DraftVersion | None) -> DraftOut:
    return DraftOut(
        id=draft.id,
        draft_type=draft.draft_type,
        doc_ids=draft.doc_ids or [],
        title=draft.title,
        current_version=_version_to_out(version) if version else None,
        created_at=draft.created_at,
    )
