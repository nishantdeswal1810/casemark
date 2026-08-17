"""Tesseract OCR with OpenCV preprocessing + per-word confidence."""
from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
import pytesseract
from PIL import Image

from app.config import settings

from .preprocess import preprocess_for_ocr

logger = logging.getLogger(__name__)


@dataclass
class OCRResult:
    text: str
    mean_confidence: float
    word_count: int
    np_image: np.ndarray | None


def run_tesseract(png_bytes: bytes) -> OCRResult:
    """OCR a single page image and return text + average word confidence (0-100).

    Runs an OpenCV preprocessing pass first (grayscale → upscale → denoise → deskew →
    adaptive threshold) which dramatically improves accuracy on low-res scans and
    photocopier noise. Falls back to the raw image if preprocessing throws.
    """
    pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd

    try:
        np_img, pil_img = preprocess_for_ocr(png_bytes)
    except Exception as exc:  # noqa: BLE001
        logger.warning("OCR preprocessing failed (%s) — using raw image", exc)
        import io
        pil_img = Image.open(io.BytesIO(png_bytes))
        if pil_img.mode != "RGB":
            pil_img = pil_img.convert("RGB")
        np_img = np.array(pil_img)

    # PSM 4 = "assume a single column of text of variable sizes" — typical for legal pages.
    data = pytesseract.image_to_data(pil_img, output_type=pytesseract.Output.DICT, config="--psm 4")
    confs: list[float] = []
    words: list[str] = []
    for w, c in zip(data.get("text", []), data.get("conf", [])):
        try:
            cv = float(c)
        except (TypeError, ValueError):
            continue
        if cv < 0:
            continue
        if w and w.strip():
            confs.append(cv)
            words.append(w)
    text = pytesseract.image_to_string(pil_img, config="--psm 4")
    mean_conf = float(np.mean(confs)) if confs else 0.0
    return OCRResult(text=text, mean_confidence=mean_conf, word_count=len(words), np_image=np_img)
