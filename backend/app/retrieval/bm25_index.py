"""On-disk BM25 index over chunk texts."""
from __future__ import annotations

import asyncio
import logging
import pickle
import re
from pathlib import Path
from typing import Any

from rank_bm25 import BM25Okapi

from app.config import settings

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'\-]*")


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text or "")]


class _BM25State:
    bm25: BM25Okapi | None = None
    chunk_ids: list[str] = []
    metas: list[dict[str, Any]] = []
    docs: list[str] = []


_state = _BM25State()
_rebuild_lock = asyncio.Lock()


async def rebuild_bm25_async() -> None:
    from .vector_store import all_chunks_for_bm25

    async with _rebuild_lock:
        rows = await all_chunks_for_bm25()
        ids = [r["chunk_id"] for r in rows]
        docs = [r["text"] for r in rows]
        metas = [r["metadata"] for r in rows]
        tokenised = [_tokenize(d) for d in docs]
        bm25 = BM25Okapi(tokenised) if tokenised else None
        _state.bm25 = bm25
        _state.chunk_ids = ids
        _state.docs = docs
        _state.metas = metas

        Path(settings.bm25_path).parent.mkdir(parents=True, exist_ok=True)
        with open(settings.bm25_path, "wb") as f:
            pickle.dump({"ids": ids, "docs": docs, "metas": metas}, f)


def load_bm25_from_disk() -> None:
    p = Path(settings.bm25_path)
    if not p.exists():
        return
    with open(p, "rb") as f:
        data = pickle.load(f)
    docs = data["docs"]
    tokenised = [_tokenize(d) for d in docs]
    _state.bm25 = BM25Okapi(tokenised) if tokenised else None
    _state.chunk_ids = data["ids"]
    _state.docs = docs
    _state.metas = data["metas"]


def bm25_search(query: str, k: int) -> list[dict[str, Any]]:
    if _state.bm25 is None or not _state.chunk_ids:
        return []
    toks = _tokenize(query)
    if not toks:
        return []
    scores = _state.bm25.get_scores(toks)
    order = sorted(range(len(scores)), key=lambda i: -scores[i])[:k]
    return [
        {
            "chunk_id": _state.chunk_ids[i],
            "text": _state.docs[i],
            "metadata": _state.metas[i],
            "score": float(scores[i]),
        }
        for i in order
        if scores[i] > 0
    ]
