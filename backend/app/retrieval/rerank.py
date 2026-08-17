"""Local cross-encoder rerank via fastembed."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

logger = logging.getLogger(__name__)

_reranker = None


def _get_reranker():
    global _reranker
    if _reranker is None:
        try:
            from fastembed.rerank.cross_encoder import TextCrossEncoder
            _reranker = TextCrossEncoder(model_name="Xenova/ms-marco-MiniLM-L-6-v2")
        except Exception as exc:  # noqa: BLE001
            logger.warning("fastembed reranker init failed (%s) — using LLM-judge rerank instead", exc)
            _reranker = False
    return _reranker


async def rerank(query: str, candidates: list[dict[str, Any]], top_k: int = 6) -> list[dict[str, Any]]:
    if not candidates:
        return []
    r = _get_reranker()
    if not r:
        return await _llm_rerank(query, candidates, top_k)
    docs = [c["text"] for c in candidates]

    def _score() -> list[float]:
        try:
            return list(r.rerank(query, docs))  # generator → list of floats
        except Exception as exc:  # noqa: BLE001
            logger.warning("rerank failed (%s); falling back to original order", exc)
            return [c.get("score", 0.0) for c in candidates]

    scores = await asyncio.to_thread(_score)
    for c, s in zip(candidates, scores):
        c["rerank_score"] = float(s)
    candidates.sort(key=lambda x: -x.get("rerank_score", 0.0))
    return candidates[:top_k]


async def _llm_rerank(query: str, candidates: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
    """Fallback: ask Gemini Flash to score each candidate's relevance 0-1."""
    from app.llm import get_llm
    from pydantic import BaseModel

    class _Scores(BaseModel):
        scores: list[float]

    bullets = "\n".join(f"[{i}] {c['text'][:600]}" for i, c in enumerate(candidates))
    prompt = (
        f"Query: {query}\n\nCandidates (one per line, indexed):\n{bullets}\n\n"
        "Return a list of relevance scores 0..1 in candidate order."
    )
    llm = get_llm()
    try:
        out = await llm.structured(prompt=prompt, schema=_Scores, temperature=0.0)
        scores = list(getattr(out, "scores", [])) if not isinstance(out, dict) else list(out.get("scores", []))
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM rerank failed (%s); returning original order", exc)
        scores = [c.get("score", 0.0) for c in candidates]
    for c, s in zip(candidates, scores):
        c["rerank_score"] = float(s)
    candidates.sort(key=lambda x: -x.get("rerank_score", 0.0))
    return candidates[:top_k]
