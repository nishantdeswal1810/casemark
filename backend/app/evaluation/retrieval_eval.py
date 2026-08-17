"""Retrieval eval: P@k, R@k, MRR, NDCG over labeled (query, relevant_chunk_id) pairs.

Labels are matched by *substring presence*: a candidate chunk counts as relevant if it contains
the gold-snippet text. This keeps ground-truth authoring cheap (no chunk-id pinning required).
"""
from __future__ import annotations

import math
from typing import Any

from app.retrieval import hybrid_search


def _dcg(rels: list[int]) -> float:
    return sum((rel / math.log2(i + 2)) for i, rel in enumerate(rels))


def _ndcg(rels: list[int], k: int) -> float:
    ideal = sorted(rels, reverse=True)
    idcg = _dcg(ideal[:k]) or 1.0
    return _dcg(rels[:k]) / idcg


async def evaluate_retrieval(ground_truth: dict[str, Any]) -> dict[str, Any]:
    queries = ground_truth.get("retrieval_queries", []) or []
    if not queries:
        return {"summary": {}, "per_query": []}

    p5_sum = r10_sum = mrr_sum = ndcg10_sum = 0.0
    per_q: list[dict[str, Any]] = []
    n = 0
    for q in queries:
        query = q.get("query", "")
        snippets: list[str] = [s.lower() for s in q.get("relevant_snippets", [])]
        if not query or not snippets:
            continue
        hits = await hybrid_search(query, k=20, rerank_k=20)
        rels: list[int] = []
        for h in hits:
            text = (h.get("text") or "").lower()
            rels.append(1 if any(s in text for s in snippets) else 0)
        # Metrics
        p5 = sum(rels[:5]) / 5.0
        r10 = (sum(rels[:10]) > 0) * 1.0 if not any(rels) else min(1.0, sum(rels[:10]) / max(sum(rels), 1))
        mrr = 0.0
        for i, r in enumerate(rels, 1):
            if r:
                mrr = 1.0 / i
                break
        ndcg10 = _ndcg(rels, 10)
        p5_sum += p5; r10_sum += r10; mrr_sum += mrr; ndcg10_sum += ndcg10
        n += 1
        per_q.append({"query": query, "P@5": p5, "R@10": r10, "MRR": mrr, "NDCG@10": ndcg10})

    summary = {
        "P@5": p5_sum / max(n, 1),
        "R@10": r10_sum / max(n, 1),
        "MRR": mrr_sum / max(n, 1),
        "NDCG@10": ndcg10_sum / max(n, 1),
        "n": n,
    }
    return {"summary": summary, "per_query": per_q}
