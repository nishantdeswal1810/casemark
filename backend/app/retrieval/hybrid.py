"""Hybrid retrieval: vector + BM25 → RRF fusion → cross-encoder rerank."""
from __future__ import annotations

import logging
from typing import Any

from app.config import settings
from app.llm import get_embedder

from .bm25_index import bm25_search
from .rerank import rerank as rerank_fn
from .vector_store import vector_search

logger = logging.getLogger(__name__)


def _rrf(rank_lists: list[list[str]], k: int = 60) -> dict[str, float]:
    scores: dict[str, float] = {}
    for lst in rank_lists:
        for rank, doc_id in enumerate(lst):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank + 1)
    return scores


async def hybrid_search(
    query: str,
    k: int | None = None,
    *,
    doc_ids: list[str] | None = None,
    rerank: bool = True,
    rerank_k: int | None = None,
) -> list[dict[str, Any]]:
    """Return ranked chunks with metadata for a query.

    - vector + bm25 → RRF (k=`settings.rrf_k`)
    - optional cross-encoder rerank to top `rerank_k`
    - optional filter to a subset of doc_ids
    """
    k = k or settings.retrieval_top_k
    rerank_k = rerank_k or settings.rerank_top_k

    where: dict[str, Any] | None = None
    if doc_ids:
        where = {"doc_id": {"$in": doc_ids}} if len(doc_ids) > 1 else {"doc_id": doc_ids[0]}

    embedder = get_embedder()
    q_emb = await embedder.embed_one(query, task="RETRIEVAL_QUERY")

    vec_hits = await vector_search(q_emb, k=k * 2, where=where)
    bm_hits = bm25_search(query, k=k * 2)
    if doc_ids:
        allowed = set(doc_ids)
        bm_hits = [h for h in bm_hits if (h.get("metadata") or {}).get("doc_id") in allowed]

    vec_ids = [h["chunk_id"] for h in vec_hits]
    bm_ids = [h["chunk_id"] for h in bm_hits]
    rrf_scores = _rrf([vec_ids, bm_ids], k=settings.rrf_k)

    # Merge metadata + text from whichever source has it
    merged: dict[str, dict[str, Any]] = {}
    for h in vec_hits + bm_hits:
        cid = h["chunk_id"]
        if cid not in merged:
            merged[cid] = h
    candidates: list[dict[str, Any]] = []
    for cid, score in sorted(rrf_scores.items(), key=lambda kv: -kv[1])[: max(k * 2, 20)]:
        if cid not in merged:
            continue
        c = dict(merged[cid])
        c["score"] = float(score)
        candidates.append(c)

    if not rerank or not candidates:
        return candidates[:rerank_k]

    return await rerank_fn(query, candidates, top_k=rerank_k)
