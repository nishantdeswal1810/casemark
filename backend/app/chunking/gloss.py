"""Optional one-line chunk glosses via Gemini Flash. Disabled by default to keep ingest fast."""
from __future__ import annotations

import asyncio
import logging

from app.config import settings
from app.llm import get_llm

logger = logging.getLogger(__name__)


async def gloss_chunks(texts: list[str], batch_size: int = 10) -> list[str]:
    if not texts:
        return []
    llm = get_llm()
    out: list[str] = [""] * len(texts)

    async def _gloss_one(idx: int, text: str) -> None:
        try:
            r = await llm.text(
                prompt=("Summarise the following passage in 12 words or fewer, focused on its key facts. "
                        f"Passage:\n{text[:1800]}"),
                model=settings.gemini_flash_model,
                temperature=0.0,
                max_output_tokens=64,
            )
            out[idx] = r
        except Exception as exc:  # noqa: BLE001
            logger.debug("gloss failed for chunk %d: %s", idx, exc)
            out[idx] = ""

    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        await asyncio.gather(*[_gloss_one(i + j, t) for j, t in enumerate(batch)])
    return out
