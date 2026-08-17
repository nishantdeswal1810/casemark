"""Verify that a claim is supported by a candidate set of chunks. Used in drafting postprocess."""
from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel, Field

from app.config import settings
from app.llm import get_llm

logger = logging.getLogger(__name__)


class CiteCheckResult(BaseModel):
    supported: bool = Field(description="True only if the claim is explicitly supported by at least one chunk")
    supporting_chunk_ids: list[str] = Field(default_factory=list)
    rationale: str = ""


def _candidate_block(candidates: list[dict[str, Any]]) -> str:
    return "\n\n".join(
        f"[chunk_id={c['chunk_id']}] (doc={c.get('metadata', {}).get('filename','?')} "
        f"p{c.get('metadata', {}).get('page_no','?')})\n{c['text'][:1200]}"
        for c in candidates
    )


async def cite_check(claim: str, candidates: list[dict[str, Any]]) -> CiteCheckResult:
    """Decide whether `claim` is supported by any candidate chunk.

    Uses Gemini Flash with structured output. Returns supporting chunk ids on success.
    Falls back to lenient acceptance only if the call itself fails (network); ungrounded claims
    must NOT be silently accepted.
    """
    if not candidates:
        return CiteCheckResult(supported=False, rationale="no_candidates")
    llm = get_llm()
    prompt = (
        "Decide if the CLAIM is *explicitly* supported by any of the CHUNKS. "
        "A claim is supported only if at least one chunk states the same fact. "
        "Paraphrase is fine; inference, extrapolation, or assumption is NOT.\n\n"
        f"CLAIM:\n{claim}\n\n"
        f"CHUNKS:\n{_candidate_block(candidates)}\n\n"
        "Return JSON. supporting_chunk_ids must be a subset of the chunk_id values shown above."
    )
    try:
        res = await llm.structured(
            prompt=prompt,
            schema=CiteCheckResult,
            system="You are a strict evidence verifier for legal memos.",
            model=settings.gemini_flash_model,
            temperature=0.0,
        )
        if isinstance(res, CiteCheckResult):
            return res
        if isinstance(res, dict):
            return CiteCheckResult.model_validate(res)
        return CiteCheckResult(supported=False, rationale="parse_failed")
    except Exception as exc:  # noqa: BLE001
        logger.warning("cite_check failed: %s — defaulting to unsupported", exc)
        return CiteCheckResult(supported=False, rationale=f"call_failed:{exc}")
