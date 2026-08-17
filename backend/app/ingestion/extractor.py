"""Structured field extraction over concatenated document text using Gemini's response_schema."""
from __future__ import annotations

import logging

from app.llm import get_llm
from app.schemas.extraction import ExtractedFields

logger = logging.getLogger(__name__)

SYSTEM = (
    "You are a legal document analyst. Given a document's raw text, extract structured fields. "
    "Be strict: if a field is not stated in the text, leave it empty rather than guess. "
    "Distinguish parties (people, companies) from references to third parties. "
    "Resolve dates to ISO 8601 only when the year is unambiguous in the document."
)


def _build_prompt(text: str) -> str:
    snippet = text[:30000]  # cap to control context
    return (
        "Document text follows between triple backticks. Extract the requested fields. "
        "Return ONLY JSON matching the response_schema.\n\n```\n"
        f"{snippet}\n```"
    )


async def extract_fields(full_text: str) -> ExtractedFields:
    if not full_text.strip():
        return ExtractedFields()
    llm = get_llm()
    try:
        parsed = await llm.structured(
            prompt=_build_prompt(full_text),
            schema=ExtractedFields,
            system=SYSTEM,
            temperature=0.0,
        )
        if isinstance(parsed, ExtractedFields):
            return parsed
        if isinstance(parsed, dict):
            return ExtractedFields.model_validate(parsed)
        return ExtractedFields()
    except Exception as exc:  # noqa: BLE001
        logger.exception("structured extraction failed: %s", exc)
        return ExtractedFields()
