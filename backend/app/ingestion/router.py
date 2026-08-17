"""Per-page extraction router — picks the cheapest method that produces usable text."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from app.config import settings

from .docx_loader import extract_docx
from .image_loader import image_to_png_bytes
from .ocr_tesseract import run_tesseract
from .ocr_vision import gemini_vision_ocr
from .pdf_text import extract_pdf_pages, render_page_to_png
from .quality import likely_handwriting, score_pdf_page_text

logger = logging.getLogger(__name__)


def _looks_garbled(text: str) -> bool:
    """Heuristic for "Tesseract returned junk even though confidence wasn't catastrophic".

    Signals: too many 1-2 char tokens, too many tokens with internal punctuation/digits in
    weird positions, low ratio of dictionary-shaped words (>=4 alpha chars). Cheap, no NLP.
    """
    if not text or not text.strip():
        return True
    tokens = [t for t in text.split() if t]
    if len(tokens) < 6:
        return False  # too short to judge — let confidence decide
    short = sum(1 for t in tokens if len(t) <= 2)
    alpha_long = sum(1 for t in tokens if len(t) >= 4 and sum(c.isalpha() for c in t) / len(t) > 0.7)
    short_ratio = short / len(tokens)
    long_ratio = alpha_long / len(tokens)
    # Lots of short fragments and very few well-formed long words → garbled.
    return short_ratio > 0.45 and long_ratio < 0.25


@dataclass
class RoutedPage:
    page_no: int
    text: str
    source_method: str  # pdf_text | tesseract | gemini_vision | docx | image | text
    confidence: float  # 0..1
    low_confidence: bool
    route_reason: str


async def route_pdf(path: str | Path) -> list[RoutedPage]:
    pages = extract_pdf_pages(path)
    out: list[RoutedPage] = []
    for ep in pages:
        quality = score_pdf_page_text(ep.text, ep.width, ep.height, ep.image_area_ratio)
        if not quality.needs_ocr:
            out.append(
                RoutedPage(
                    page_no=ep.page_no,
                    text=ep.text,
                    source_method="pdf_text",
                    confidence=1.0,
                    low_confidence=False,
                    route_reason="pdf_text_ok",
                )
            )
            continue

        png = render_page_to_png(path, ep.page_no, dpi=settings.ocr_dpi)
        try:
            tess = run_tesseract(png)
        except Exception as exc:  # noqa: BLE001
            logger.warning("tesseract failed on %s p%s: %s — escalating to vision", path, ep.page_no, exc)
            tess = None  # type: ignore[assignment]

        handwriting = bool(tess and likely_handwriting(tess.np_image))
        low_conf = bool(tess and tess.mean_confidence < settings.ocr_low_conf)
        # Even when confidence is "ok", a high garbage ratio (lots of short non-alphabetic tokens)
        # is a strong signal Tesseract hallucinated through noise — escalate to Vision.
        garbled = bool(tess and _looks_garbled(tess.text))

        if tess is None or low_conf or handwriting or garbled or tess.word_count < 8:
            try:
                vision_text = await gemini_vision_ocr(png)
                out.append(
                    RoutedPage(
                        page_no=ep.page_no,
                        text=vision_text,
                        source_method="gemini_vision",
                        confidence=0.8 if "[???]" not in vision_text else 0.55,
                        low_confidence="[???]" in vision_text,
                        route_reason=(
                            "handwriting" if handwriting else "tesseract_low_conf" if tess else "tesseract_failed"
                        ),
                    )
                )
            except Exception as exc:  # noqa: BLE001
                logger.exception("gemini vision failed on %s p%s: %s", path, ep.page_no, exc)
                out.append(
                    RoutedPage(
                        page_no=ep.page_no,
                        text=(tess.text if tess else ""),
                        source_method="tesseract" if tess else "pdf_text",
                        confidence=(tess.mean_confidence / 100.0) if tess else 0.0,
                        low_confidence=True,
                        route_reason="vision_failed_kept_fallback",
                    )
                )
        else:
            out.append(
                RoutedPage(
                    page_no=ep.page_no,
                    text=tess.text,
                    source_method="tesseract",
                    confidence=tess.mean_confidence / 100.0,
                    low_confidence=False,
                    route_reason="tesseract_ok",
                )
            )
    return out


async def route_image(path: str | Path) -> list[RoutedPage]:
    png = image_to_png_bytes(path)
    try:
        tess = run_tesseract(png)
    except Exception as exc:  # noqa: BLE001
        logger.warning("tesseract failed on image %s: %s", path, exc)
        tess = None  # type: ignore[assignment]

    handwriting = bool(tess and likely_handwriting(tess.np_image))
    low_conf = bool(tess and tess.mean_confidence < settings.ocr_low_conf)
    garbled = bool(tess and _looks_garbled(tess.text))

    if tess is None or low_conf or handwriting or garbled or tess.word_count < 8:
        text = await gemini_vision_ocr(png)
        return [
            RoutedPage(
                page_no=1,
                text=text,
                source_method="gemini_vision",
                confidence=0.8 if "[???]" not in text else 0.55,
                low_confidence="[???]" in text,
                route_reason=("handwriting" if handwriting else "tesseract_low_conf" if tess else "tesseract_failed"),
            )
        ]
    return [
        RoutedPage(
            page_no=1,
            text=tess.text,
            source_method="tesseract",
            confidence=tess.mean_confidence / 100.0,
            low_confidence=False,
            route_reason="tesseract_ok",
        )
    ]


async def route_docx(path: str | Path) -> list[RoutedPage]:
    text = extract_docx(path)
    return [RoutedPage(1, text, "docx", 1.0, False, "docx_text")]


async def route_text(path: str | Path) -> list[RoutedPage]:
    text = Path(path).read_text(encoding="utf-8", errors="ignore")
    return [RoutedPage(1, text, "text", 1.0, False, "plain_text")]


async def route_document(path: str | Path, mime: str) -> list[RoutedPage]:
    p = Path(path)
    ext = p.suffix.lower()
    if mime == "application/pdf" or ext == ".pdf":
        return await route_pdf(p)
    if mime.startswith("image/") or ext in {".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp"}:
        return await route_image(p)
    if mime in {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"} or ext == ".docx":
        return await route_docx(p)
    if mime.startswith("text/") or ext in {".txt", ".md"}:
        return await route_text(p)
    raise ValueError(f"Unsupported mime/extension: {mime} ({ext})")
