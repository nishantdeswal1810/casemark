"""Helpers for raw image inputs (JPEG/PNG)."""
from __future__ import annotations

import io
from pathlib import Path

from PIL import Image


def image_to_png_bytes(path: str | Path) -> bytes:
    img = Image.open(path)
    if img.mode != "RGB":
        img = img.convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
