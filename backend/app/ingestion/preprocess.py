"""OpenCV preprocessing for noisy scans before Tesseract.

The pipeline below runs in a few cheap steps designed for legal scans:

1. **Grayscale** — Tesseract works on luminance, colour just adds noise.
2. **Upscale to 1600px wide** — low-res scans (e.g. 200dpi) lose pixel detail; upscaling with
   `cv2.INTER_CUBIC` gives Tesseract more to chew on.
3. **Denoise** (`fastNlMeansDenoising`) — kills speckle from photocopier scans.
4. **Deskew** — estimate the rotation angle from the minAreaRect of dark pixels, rotate flat.
5. **Adaptive threshold** — binarises the page robustly under uneven lighting.

Returns a numpy uint8 array suitable for `pytesseract.image_to_data` / `image_to_string`.
"""
from __future__ import annotations

import io
import logging

import cv2
import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)

TARGET_WIDTH = 1600  # px — empirically a sweet spot for 11-inch pages
DESKEW_MAX_DEG = 15.0


def _to_gray(arr: np.ndarray) -> np.ndarray:
    if arr.ndim == 2:
        return arr
    if arr.shape[2] == 4:
        arr = cv2.cvtColor(arr, cv2.COLOR_BGRA2BGR)
    return cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)


def _upscale(arr: np.ndarray, target_w: int = TARGET_WIDTH) -> np.ndarray:
    h, w = arr.shape[:2]
    if w >= target_w:
        return arr
    scale = target_w / float(w)
    new_size = (int(w * scale), int(h * scale))
    return cv2.resize(arr, new_size, interpolation=cv2.INTER_CUBIC)


def _denoise(arr: np.ndarray) -> np.ndarray:
    # `h` controls strength — 10 is a balanced default for printed text.
    return cv2.fastNlMeansDenoising(arr, h=10, templateWindowSize=7, searchWindowSize=21)


def _deskew(arr: np.ndarray) -> np.ndarray:
    """Rotate the image so text lines are horizontal. Conservative — only rotates if the
    estimated angle is within ±DESKEW_MAX_DEG, otherwise leaves the image alone (avoids
    flipping graphics-heavy pages 90°)."""
    # Invert + threshold to highlight dark text.
    inv = cv2.bitwise_not(arr)
    _thr, binimg = cv2.threshold(inv, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    coords = np.column_stack(np.where(binimg > 0))
    if coords.size == 0:
        return arr
    angle = cv2.minAreaRect(coords)[-1]
    # OpenCV reports angle in [-90, 0); normalise to a small-tilt convention.
    if angle < -45:
        angle = -(90 + angle)
    else:
        angle = -angle
    if abs(angle) > DESKEW_MAX_DEG:
        return arr  # too aggressive, likely a misread
    if abs(angle) < 0.3:
        return arr  # already straight, skip the warp
    h, w = arr.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(arr, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _threshold(arr: np.ndarray) -> np.ndarray:
    return cv2.adaptiveThreshold(
        arr, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, blockSize=31, C=15
    )


def preprocess_for_ocr(png_bytes: bytes) -> tuple[np.ndarray, Image.Image]:
    """Run the OCR-prep pipeline on a PNG byte buffer.

    Returns `(numpy_array, pil_image)` — the array is what we hand to Tesseract; the PIL image
    is convenient for things like image_to_string fallback.
    """
    img = Image.open(io.BytesIO(png_bytes))
    if img.mode not in ("L", "RGB"):
        img = img.convert("RGB")
    arr = np.array(img)
    gray = _to_gray(arr)
    upscaled = _upscale(gray)
    denoised = _denoise(upscaled)
    deskewed = _deskew(denoised)
    binarised = _threshold(deskewed)
    pil = Image.fromarray(binarised)
    return binarised, pil
