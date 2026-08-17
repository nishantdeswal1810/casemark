"""ChromaDB persistent client wrapper with Gemini embeddings."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.config import settings
from app.db import models
from app.llm import get_embedder

logger = logging.getLogger(__name__)

_client: chromadb.PersistentClient | None = None
_lock = asyncio.Lock()
COLLECTION = "chunks_v1"


def _get_client() -> chromadb.PersistentClient:
    global _client
    if _client is None:
        _client = chromadb.PersistentClient(
            path=settings.chroma_dir,
            settings=ChromaSettings(anonymized_telemetry=False, allow_reset=True),
        )
    return _client


def _collection():
    return _get_client().get_or_create_collection(name=COLLECTION, metadata={"hnsw:space": "cosine"})


async def upsert_chunks(chunks: list[models.Chunk], *, filename: str = "") -> None:
    if not chunks:
        return
    texts = [c.text for c in chunks]
    embedder = get_embedder()
    embeddings = await embedder.embed(texts, task="RETRIEVAL_DOCUMENT")
    metadatas: list[dict[str, Any]] = [
        {
            "doc_id": c.doc_id,
            "page_no": c.page_no,
            "section_path": c.section_path or "",
            "source_method": c.source_method,
            "low_conf": bool(c.low_conf),
            "filename": filename,
        }
        for c in chunks
    ]
    ids = [c.id for c in chunks]
    async with _lock:
        col = _collection()
        await asyncio.to_thread(col.upsert, ids=ids, embeddings=embeddings, metadatas=metadatas, documents=texts)


async def vector_search(query_embedding: list[float], k: int, where: dict[str, Any] | None = None
                        ) -> list[dict[str, Any]]:
    col = _collection()
    res = await asyncio.to_thread(
        col.query,
        query_embeddings=[query_embedding],
        n_results=k,
        where=where,
        include=["metadatas", "documents", "distances"],
    )
    if not res or not res.get("ids"):
        return []
    ids = res["ids"][0]
    docs = res["documents"][0]
    metas = res["metadatas"][0]
    dists = res["distances"][0]
    out: list[dict[str, Any]] = []
    for i, _id in enumerate(ids):
        out.append(
            {
                "chunk_id": _id,
                "text": docs[i],
                "metadata": metas[i],
                "distance": float(dists[i]),
                "score": 1.0 - float(dists[i]),  # cosine similarity proxy
            }
        )
    return out


async def delete_doc_chunks(doc_id: str) -> None:
    col = _collection()
    await asyncio.to_thread(col.delete, where={"doc_id": doc_id})


async def all_chunks_for_bm25() -> list[dict[str, Any]]:
    col = _collection()
    res = await asyncio.to_thread(col.get, include=["documents", "metadatas"])
    out: list[dict[str, Any]] = []
    for i, _id in enumerate(res.get("ids", [])):
        out.append({"chunk_id": _id, "text": res["documents"][i], "metadata": res["metadatas"][i]})
    return out
