from __future__ import annotations

from .base import LLMProvider
from .gemini import GeminiProvider

_llm: LLMProvider | None = None


def get_llm() -> LLMProvider:
    global _llm
    if _llm is None:
        _llm = GeminiProvider()
    return _llm
