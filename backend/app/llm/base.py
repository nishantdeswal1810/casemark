from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class LLMProvider(ABC):
    """Minimal provider ABC so a non-Gemini provider can be slotted in later
    without touching the rest of the codebase."""

    @abstractmethod
    async def text(self, *, prompt: str, system: str | None = None, model: str | None = None,
                   temperature: float = 0.2, max_output_tokens: int = 4096) -> str: ...

    @abstractmethod
    async def structured(self, *, prompt: str, schema: type, system: str | None = None,
                         model: str | None = None, temperature: float = 0.0) -> Any: ...

    @abstractmethod
    async def vision(self, *, image_bytes: bytes, mime: str, prompt: str,
                     model: str | None = None) -> str: ...
