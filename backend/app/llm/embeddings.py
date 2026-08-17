"""Embedding provider.

Default path: Gemini embeddings (`gemini-embedding-001`). On 404/quota-exhaustion errors we
automatically fall back to a local `fastembed` model (BAAI/bge-small-en-v1.5, 384d) so retrieval
keeps working without a paid Gemini plan. Set `USE_LOCAL_EMBEDDINGS=1` to skip Gemini entirely.
"""
from __future__ import annotations

import asyncio
import logging

from google import genai

from app.config import settings

logger = logging.getLogger(__name__)


class EmbeddingProvider:
    def __init__(self) -> None:
        self.use_local = settings.use_local_embeddings or not settings.gemini_api_key
        self._client = (
            genai.Client(api_key=settings.gemini_api_key)
            if settings.gemini_api_key and not self.use_local
            else None
        )
        self.model = settings.gemini_embed_model
        self._local = None
        self._local_dim = 384  # bge-small-en-v1.5
        self.dim = self._local_dim if self.use_local else 768
        self._switched_to_local = False

    def _get_local(self):
        if self._local is None:
            try:
                from fastembed import TextEmbedding
                self._local = TextEmbedding(model_name="BAAI/bge-small-en-v1.5")
                logger.info("loaded local fastembed model BAAI/bge-small-en-v1.5")
            except Exception as exc:  # noqa: BLE001
                logger.error("local fastembed init failed: %s", exc)
                self._local = False  # poison so we don't retry
        return self._local

    async def embed(self, texts: list[str], task: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
        if not texts:
            return []
        if self.use_local or self._switched_to_local or self._client is None:
            return await self._embed_local(texts)
        try:
            return await self._embed_gemini(texts, task=task)
        except Exception as exc:  # noqa: BLE001
            msg = str(exc).lower()
            recoverable = ("404", "not_found", "resource_exhausted", "quota", "429",
                           "403", "permission_denied", "401")
            if any(s in msg for s in recoverable):
                logger.warning("gemini embeddings unavailable (%s) — switching to local fastembed", exc)
                self._switched_to_local = True
                self.dim = self._local_dim
                return await self._embed_local(texts)
            raise

    async def embed_one(self, text: str, task: str = "RETRIEVAL_QUERY") -> list[float]:
        res = await self.embed([text], task=task)
        return res[0] if res else []

    async def _embed_gemini(self, texts: list[str], task: str) -> list[list[float]]:
        def _call(batch: list[str]) -> list[list[float]]:
            resp = self._client.models.embed_content(
                model=self.model,
                contents=batch,
                config={"task_type": task},
            )
            return [list(e.values) for e in resp.embeddings]

        out: list[list[float]] = []
        for i in range(0, len(texts), 16):
            out.extend(await asyncio.to_thread(_call, texts[i : i + 16]))
        return out

    async def _embed_local(self, texts: list[str]) -> list[list[float]]:
        model = self._get_local()
        if not model:
            return [self._hash_vec(t) for t in texts]

        def _call(batch: list[str]) -> list[list[float]]:
            return [list(v) for v in model.embed(batch)]

        out: list[list[float]] = []
        for i in range(0, len(texts), 32):
            out.extend(await asyncio.to_thread(_call, texts[i : i + 32]))
        return out

    def _hash_vec(self, text: str) -> list[float]:
        """Last-resort deterministic vector — only used when even fastembed is unavailable."""
        import hashlib
        h = hashlib.sha256(text.encode("utf-8")).digest()
        vec = [(b - 128) / 128.0 for b in h]
        return (vec * ((self.dim // len(vec)) + 1))[: self.dim]


_embedder: EmbeddingProvider | None = None


def get_embedder() -> EmbeddingProvider:
    global _embedder
    if _embedder is None:
        _embedder = EmbeddingProvider()
    return _embedder


def reset_embedder() -> None:
    """Useful in tests / config reloads."""
    global _embedder
    _embedder = None
