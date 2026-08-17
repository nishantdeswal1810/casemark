"""End-to-end ingestion: route → pages → structured fields → chunk → index. Emits SSE events."""
from __future__ import annotations

import logging
import time
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import models
from app.db.base import SessionLocal
from app.workers.events import event_bus

from .extractor import extract_fields
from .router import route_document

logger = logging.getLogger(__name__)


async def _emit(doc_id: str, stage: str, status: str, **detail) -> None:
    await event_bus.publish(
        f"doc:{doc_id}",
        {"doc_id": doc_id, "stage": stage, "status": status, "detail": detail},
    )


async def _record_stage(session: AsyncSession, doc_id: str, stage: str, status: str, duration_ms: float = 0.0, **detail) -> None:
    session.add(
        models.StageEvent(
            doc_id=doc_id, stage=stage, status=status, duration_ms=duration_ms, detail=detail or {}
        )
    )


async def _update_status(session: AsyncSession, doc_id: str, status: str, stage: str | None = None, **fields) -> None:
    doc = await session.get(models.Document, doc_id)
    if not doc:
        return
    doc.status = status
    if stage:
        doc.stage = stage
    for k, v in fields.items():
        setattr(doc, k, v)
    await session.flush()


async def ingest_document(doc_id: str) -> None:
    """Run the full pipeline for a single document. Designed to run as a background task."""
    from app.chunking.hierarchical import chunk_pages  # local import to avoid cycle
    from app.retrieval.vector_store import upsert_chunks
    from app.retrieval.bm25_index import rebuild_bm25_async

    async with SessionLocal() as session:
        doc = await session.get(models.Document, doc_id)
        if not doc:
            logger.error("ingest_document: doc %s not found", doc_id)
            return

        try:
            # Stage: extract
            await _update_status(session, doc_id, "extracting", "extracting")
            await session.commit()
            await _emit(doc_id, "extracting", "start")
            t0 = time.perf_counter()
            routed_pages = await route_document(doc.file_path, doc.mime)
            dur = (time.perf_counter() - t0) * 1000
            await _record_stage(session, doc_id, "extracting", "end", duration_ms=dur,
                                methods=[p.source_method for p in routed_pages])
            await _emit(doc_id, "extracting", "end", page_count=len(routed_pages), duration_ms=dur)

            low_conf = 0
            for rp in routed_pages:
                session.add(
                    models.Page(
                        doc_id=doc_id,
                        page_no=rp.page_no,
                        text=rp.text,
                        source_method=rp.source_method,
                        confidence=rp.confidence,
                        low_confidence=rp.low_confidence,
                        bboxes=[],
                    )
                )
                if rp.low_confidence:
                    low_conf += 1
            await _update_status(session, doc_id, "indexing", "indexing",
                                 page_count=len(routed_pages), low_conf_pages=low_conf)
            await session.commit()

            full_text = "\n\n".join(p.text for p in routed_pages)

            # Stage: structured extraction
            await _emit(doc_id, "extracting_fields", "start")
            t0 = time.perf_counter()
            fields = await extract_fields(full_text)
            dur = (time.perf_counter() - t0) * 1000
            await _record_stage(session, doc_id, "extracting_fields", "end", duration_ms=dur,
                                doc_type=fields.doc_type, party_count=len(fields.parties))
            await _emit(doc_id, "extracting_fields", "end", doc_type=fields.doc_type, duration_ms=dur)

            for fname, value in [
                ("doc_type", fields.doc_type),
                ("parties", [p.model_dump() for p in fields.parties]),
                ("dates", [d.model_dump() for d in fields.dates]),
                ("monetary_amounts", [m.model_dump() for m in fields.monetary_amounts]),
                ("jurisdictions", fields.jurisdictions),
                ("clause_spans", [c.model_dump() for c in fields.clause_spans]),
                ("summary", fields.summary),
            ]:
                session.add(models.ExtractedField(doc_id=doc_id, field_name=fname, value=value, confidence=1.0))
            await _update_status(session, doc_id, "indexing", "indexing", doc_type=fields.doc_type)
            await session.commit()

            # Stage: chunking
            await _emit(doc_id, "chunking", "start")
            t0 = time.perf_counter()
            chunk_rows = chunk_pages(
                doc_id=doc_id,
                pages=[(rp.page_no, rp.text, rp.source_method, rp.low_confidence) for rp in routed_pages],
            )
            for c in chunk_rows:
                session.add(c)
            await session.commit()
            dur = (time.perf_counter() - t0) * 1000
            await _record_stage(session, doc_id, "chunking", "end", duration_ms=dur, chunk_count=len(chunk_rows))
            await _emit(doc_id, "chunking", "end", chunk_count=len(chunk_rows), duration_ms=dur)

            # Stage: indexing
            await _emit(doc_id, "indexing", "start")
            t0 = time.perf_counter()
            await upsert_chunks(chunk_rows, filename=doc.filename)
            await rebuild_bm25_async()
            dur = (time.perf_counter() - t0) * 1000
            await _record_stage(session, doc_id, "indexing", "end", duration_ms=dur)
            await _emit(doc_id, "indexing", "end", duration_ms=dur)

            await _update_status(session, doc_id, "done", "done")
            await session.commit()
            await _emit(doc_id, "done", "end")

        except Exception as exc:  # noqa: BLE001
            logger.exception("ingest failed for doc %s: %s", doc_id, exc)
            await _update_status(session, doc_id, "failed", "failed", error=str(exc)[:500])
            await session.commit()
            await _emit(doc_id, "failed", "error", error=str(exc))


async def reset_indexes_after_doc_delete(doc_id: str) -> None:
    """Optional helper — remove chunks from vector store and BM25 when a doc is deleted."""
    from app.retrieval.vector_store import delete_doc_chunks
    from app.retrieval.bm25_index import rebuild_bm25_async

    await delete_doc_chunks(doc_id)
    await rebuild_bm25_async()
