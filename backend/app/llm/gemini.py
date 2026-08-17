from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

from google import genai
from google.genai import types

from app.config import settings

from .base import LLMProvider

logger = logging.getLogger(__name__)

_RETRY_DELAY_RE = re.compile(r"retryDelay['\"]?\s*:\s*['\"]?(\d+(?:\.\d+)?)\s*s", re.IGNORECASE)


def _parse_retry_delay(message: str) -> float | None:
    """Pull the server-suggested retryDelay out of a Gemini error message, if present."""
    m = _RETRY_DELAY_RE.search(message)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


class GeminiProvider(LLMProvider):
    """Thin wrapper around google-genai with retries and structured-output helpers."""

    def __init__(self, api_key: str | None = None) -> None:
        key = api_key or settings.gemini_api_key
        if not key:
            logger.warning("GEMINI_API_KEY is empty — Gemini calls will fail at runtime")
        self._client = genai.Client(api_key=key) if key else None

    def _client_or_raise(self) -> genai.Client:
        if self._client is None:
            raise RuntimeError(
                "Gemini client not initialised. Set GEMINI_API_KEY in .env."
            )
        return self._client

    async def text(
        self,
        *,
        prompt: str,
        system: str | None = None,
        model: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int = 4096,
    ) -> str:
        client = self._client_or_raise()
        cfg = types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
        )

        def _call() -> str:
            resp = client.models.generate_content(
                model=model or settings.gemini_drafter_model,
                contents=prompt,
                config=cfg,
            )
            return (resp.text or "").strip()

        return await self._with_retry(_call)

    async def structured(
        self,
        *,
        prompt: str,
        schema: type,
        system: str | None = None,
        model: str | None = None,
        temperature: float = 0.0,
    ) -> Any:
        client = self._client_or_raise()
        cfg = types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            response_mime_type="application/json",
            response_schema=schema,
        )

        def _call() -> Any:
            resp = client.models.generate_content(
                model=model or settings.gemini_flash_model,
                contents=prompt,
                config=cfg,
            )
            parsed = getattr(resp, "parsed", None)
            if parsed is not None:
                return parsed
            return json.loads(resp.text or "{}")

        return await self._with_retry(_call)

    async def vision(
        self,
        *,
        image_bytes: bytes,
        mime: str,
        prompt: str,
        model: str | None = None,
    ) -> str:
        client = self._client_or_raise()

        def _call() -> str:
            part = types.Part.from_bytes(data=image_bytes, mime_type=mime)
            resp = client.models.generate_content(
                model=model or settings.gemini_vision_model,
                contents=[part, prompt],
                config=types.GenerateContentConfig(temperature=0.0),
            )
            return (resp.text or "").strip()

        return await self._with_retry(_call)

    async def _with_retry(self, call, attempts: int = 3, base_delay: float = 1.0):
        last_exc: Exception | None = None
        for i in range(attempts):
            try:
                return await asyncio.to_thread(call)
            except Exception as exc:  # noqa: BLE001 - propagate after retries
                last_exc = exc
                msg = str(exc)
                # Don't retry hard failures — permission denials, missing models, bad requests.
                # These won't recover by waiting.
                if any(s in msg for s in ("403", "PERMISSION_DENIED", "404", "NOT_FOUND", "400 INVALID", "401")):
                    logger.error("gemini call hit non-retryable error: %s", msg[:240])
                    raise
                # Honor server-suggested retryDelay if present, else exponential
                delay = _parse_retry_delay(msg) or base_delay * (2**i)
                # cap to a reasonable upper bound so the request loop doesn't stall too long
                delay = min(delay, 35.0)
                logger.warning(
                    "gemini call failed (attempt %s/%s): %s — retrying in %.1fs",
                    i + 1, attempts, msg[:200], delay,
                )
                await asyncio.sleep(delay)
        raise last_exc  # type: ignore[misc]
