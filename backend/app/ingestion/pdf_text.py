"""PDF text extraction via PyMuPDF."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import fitz  # PyMuPDF


@dataclass
class ExtractedPage:
    page_no: int
    text: str
    width: float
    height: float
    image_area_ratio: float


def extract_pdf_pages(path: str | Path) -> list[ExtractedPage]:
    pages: list[ExtractedPage] = []
    doc = fitz.open(path)
    try:
        for i, page in enumerate(doc, start=1):
            text = page.get_text("text") or ""
            rect = page.rect
            # PyMuPDF returns tuples for get_images: (xref, smask, width, height, bpc, colorspace, ...)
            image_area = 0.0
            for img in (page.get_images(full=True) or []):
                try:
                    if isinstance(img, dict):
                        image_area += float(img.get("width", 0)) * float(img.get("height", 0))
                    else:
                        image_area += float(img[2]) * float(img[3])
                except (IndexError, TypeError, ValueError):
                    continue
            page_area = max(rect.width * rect.height, 1.0)
            ratio = min(image_area / page_area, 1.0)
            pages.append(ExtractedPage(i, text, rect.width, rect.height, ratio))
    finally:
        doc.close()
    return pages


def render_page_to_png(path: str | Path, page_no: int, dpi: int = 300) -> bytes:
    doc = fitz.open(path)
    try:
        page = doc.load_page(page_no - 1)
        pix = page.get_pixmap(dpi=dpi)
        return pix.tobytes("png")
    finally:
        doc.close()
