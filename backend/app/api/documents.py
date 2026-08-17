"""Document upload, list, detail, status-SSE endpoints."""
from __future__ import annotations

import asyncio
import logging
import mimetypes
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sse_starlette.sse import EventSourceResponse

from app.config import settings
from app.db import models
from app.deps import db_dep
from app.ingestion.pipeline import ingest_document
from app.schemas.documents import DocumentDetail, DocumentOut, ExtractedFieldOut, PageOut
from app.workers.events import event_bus

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/documents", tags=["documents"])


def _detect_mime(filename: str) -> str:
    mime, _ = mimetypes.guess_type(filename)
    return mime or "application/octet-stream"


@router.post("", response_model=DocumentOut)
async def upload_document(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(db_dep),
):
    if not file.filename:
        raise HTTPException(status_code=400, detail="filename is required")
    doc_id = str(uuid.uuid4())
    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename).suffix or ".bin"
    save_path = upload_dir / f"{doc_id}{suffix}"
    with save_path.open("wb") as dst:
        shutil.copyfileobj(file.file, dst)
    mime = file.content_type or _detect_mime(file.filename)
    doc = models.Document(
        id=doc_id,
        filename=file.filename,
        mime=mime,
        status="queued",
        stage="queued",
        file_path=str(save_path),
    )
    session.add(doc)
    await session.commit()
    background.add_task(_safe_ingest, doc_id)
    return DocumentOut.model_validate(doc)


async def _safe_ingest(doc_id: str) -> None:
    try:
        await ingest_document(doc_id)
    except Exception:  # noqa: BLE001
        logger.exception("background ingest crashed for %s", doc_id)


@router.get("", response_model=list[DocumentOut])
async def list_documents(session: AsyncSession = Depends(db_dep)):
    rows = (await session.execute(select(models.Document).order_by(models.Document.created_at.desc()))).scalars().all()
    return [DocumentOut.model_validate(r) for r in rows]


@router.get("/{doc_id}", response_model=DocumentDetail)
async def get_document(doc_id: str, session: AsyncSession = Depends(db_dep)):
    stmt = (
        select(models.Document)
        .options(selectinload(models.Document.pages), selectinload(models.Document.fields))
        .where(models.Document.id == doc_id)
    )
    doc = (await session.execute(stmt)).scalars().first()
    if not doc:
        raise HTTPException(status_code=404, detail="document not found")
    return DocumentDetail(
        **DocumentOut.model_validate(doc).model_dump(),
        pages=[PageOut.model_validate(p) for p in sorted(doc.pages, key=lambda p: p.page_no)],
        fields=[ExtractedFieldOut.model_validate(f) for f in doc.fields],
    )


@router.delete("/{doc_id}", status_code=204)
async def delete_document(doc_id: str, session: AsyncSession = Depends(db_dep)):
    """Delete a document along with its pages, chunks, extracted fields, and vector entries.

    File on disk is left in place — `make clean` wipes those. We do best-effort cleanup of the
    Chroma collection and trigger a BM25 rebuild so retrieval stays consistent.
    """
    from app.ingestion.pipeline import reset_indexes_after_doc_delete

    doc = await session.get(models.Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="document not found")
    await session.delete(doc)  # cascades to pages, chunks, fields via FK
    await session.commit()
    try:
        await reset_indexes_after_doc_delete(doc_id)
    except Exception:  # noqa: BLE001
        logger.exception("post-delete reindex failed for %s", doc_id)
    return None


@router.get("/{doc_id}/raw")
async def get_document_raw(doc_id: str, session: AsyncSession = Depends(db_dep)):
    """Serve the original file **inline** (so the PDF/image renders in the workspace iframe
    instead of triggering a download). FastAPI's FileResponse forces attachment-disposition
    when `filename=` is set, so we set the header explicitly here.
    """
    from fastapi.responses import FileResponse

    doc = await session.get(models.Document, doc_id)
    if not doc or not doc.file_path or not Path(doc.file_path).exists():
        raise HTTPException(status_code=404, detail="file not found")
    return FileResponse(
        doc.file_path,
        media_type=doc.mime,
        headers={"Content-Disposition": f'inline; filename="{doc.filename}"'},
    )


@router.get("/{doc_id}/status")
async def document_status_stream(doc_id: str):
    """SSE stream of pipeline events. Sends initial snapshot then live updates until 'done' or 'failed'."""
    channel = f"doc:{doc_id}"
    queue = event_bus.subscribe(channel)

    async def gen():
        try:
            # Send a hello so the client knows the stream is live
            yield {"event": "ready", "data": "{}"}
            while True:
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=60.0)
                except asyncio.TimeoutError:
                    yield {"event": "ping", "data": "{}"}
                    continue
                yield {"event": "stage", "data": payload}
                # auto-close once we see a terminal event
                if '"stage": "done"' in payload or '"stage": "failed"' in payload:
                    break
        finally:
            event_bus.unsubscribe(channel, queue)

    return EventSourceResponse(gen())
