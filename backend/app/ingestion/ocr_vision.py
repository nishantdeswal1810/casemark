"""Gemini Vision fallback for low-confidence pages / handwriting."""
from __future__ import annotations

from app.llm import get_llm

VISION_PROMPT = (
    "Transcribe this document image verbatim. "
    "Preserve original line breaks. "
    "If a word or phrase is illegible, write [???] in its place. "
    "Do not summarise, infer, or add commentary. "
    "Return only the transcription."
)


async def gemini_vision_ocr(png_bytes: bytes) -> str:
    llm = get_llm()
    return await llm.vision(image_bytes=png_bytes, mime="image/png", prompt=VISION_PROMPT)
