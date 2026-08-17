"""Quality scoring helpers for page text — used to decide whether OCR / Vision fallback is needed."""
from __future__ import annotations

from dataclasses import dataclass

from app.config import settings


@dataclass
class PageQuality:
    text_density: float
    non_alpha_ratio: float
    image_only: bool
    needs_ocr: bool
    reason: str


def score_pdf_page_text(text: str, page_width: float, page_height: float, image_area_ratio: float) -> PageQuality:
    """Decide whether a PDF page's extracted text is usable as-is or whether we should fall back to OCR.

    A page is flagged for OCR if:
      - it's essentially image-only (extracted text is tiny relative to the page area), or
      - the extracted text has too many non-alphanumeric characters (typical of failed embeddings).
    """
    area = max(page_width * page_height, 1.0)
    text_density = len(text.strip()) / area
    alnum = sum(c.isalnum() for c in text)
    total_visible = sum(not c.isspace() for c in text)
    non_alpha = 1.0 - (alnum / total_visible if total_visible else 1.0)
    image_only = image_area_ratio > 0.5 and len(text.strip()) < 40

    needs_ocr = False
    reason = "ok"
    if image_only:
        needs_ocr, reason = True, "image_only_page"
    elif text_density < settings.text_density_low:
        needs_ocr, reason = True, "low_text_density"
    elif non_alpha > settings.non_alpha_high:
        needs_ocr, reason = True, "high_non_alpha"

    return PageQuality(text_density, non_alpha, image_only, needs_ocr, reason)


def likely_handwriting(np_image) -> bool:
    """Rough heuristic: handwriting has higher stroke variance and fewer horizontal text rows
    than printed text. We measure horizontal projection profile variance after edge detection.
    Cheap, ~10ms per page. False positives are fine here — they just trigger the Vision fallback."""
    try:
        import cv2  # noqa: WPS433
        import numpy as np
    except Exception:  # noqa: BLE001
        return False

    if np_image is None or np_image.size == 0:
        return False
    gray = cv2.cvtColor(np_image, cv2.COLOR_BGR2GRAY) if len(np_image.shape) == 3 else np_image
    gray = cv2.resize(gray, (800, int(gray.shape[0] * 800 / max(gray.shape[1], 1))))
    edges = cv2.Canny(gray, 80, 200)
    row_density = edges.mean(axis=1)
    if row_density.size == 0:
        return False
    var = float(np.var(row_density))
    # Printed text usually has rhythmic high-variance rows; handwriting smears the projection.
    # Threshold tuned conservatively to favour escalating to Vision OCR.
    smoothness = float(np.mean(np.abs(np.diff(row_density))))
    return smoothness < 3.5 and var < 250
