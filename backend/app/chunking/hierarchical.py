"""Hierarchical chunking: page → section (heading-aware) → sentence-window."""
from __future__ import annotations

import re
from dataclasses import dataclass

import pysbd

from app.db import models

HEADING_RE = re.compile(
    r"^\s*((?:ARTICLE|SECTION|PART|CHAPTER)\s+[IVXLC0-9]+\b.*|"  # ARTICLE I, SECTION 2
    r"[IVXLC]{1,6}\.\s+.+|"  # I., II., III.
    r"\d+\.\s+.+|"  # 1. Heading
    r"[A-Z][A-Z0-9 ,'\-]{4,}\s*$)",  # ALL CAPS HEADING
    re.MULTILINE,
)

WINDOW_TOKENS = 400
OVERLAP_TOKENS = 50
WORDS_PER_TOKEN = 0.75  # rough


@dataclass
class _SectionSpan:
    title: str
    start: int
    end: int


def _split_sections(text: str) -> list[_SectionSpan]:
    matches = list(HEADING_RE.finditer(text))
    if not matches:
        return [_SectionSpan(title="body", start=0, end=len(text))]
    spans: list[_SectionSpan] = []
    if matches[0].start() > 0:
        spans.append(_SectionSpan(title="preamble", start=0, end=matches[0].start()))
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        title = m.group(0).strip()[:120]
        spans.append(_SectionSpan(title=title, start=m.start(), end=end))
    return spans


def _segment_sentences(text: str) -> list[str]:
    if not text.strip():
        return []
    seg = pysbd.Segmenter(language="en", clean=False)
    try:
        return [s.strip() for s in seg.segment(text) if s.strip()]
    except Exception:
        return [text]


def _window_chunks(sentences: list[str], window_tokens: int = WINDOW_TOKENS,
                   overlap_tokens: int = OVERLAP_TOKENS) -> list[str]:
    """Greedy sentence-window chunks with token-count overlap (approximate via word count)."""
    if not sentences:
        return []
    target_words = int(window_tokens / WORDS_PER_TOKEN)
    overlap_words = int(overlap_tokens / WORDS_PER_TOKEN)

    out: list[str] = []
    buf: list[str] = []
    buf_words = 0
    for s in sentences:
        sw = max(len(s.split()), 1)
        if buf and buf_words + sw > target_words:
            out.append(" ".join(buf).strip())
            # rebuild buffer keeping ~overlap_words tail
            tail: list[str] = []
            t_words = 0
            for prev in reversed(buf):
                pw = max(len(prev.split()), 1)
                if t_words + pw > overlap_words:
                    break
                tail.insert(0, prev)
                t_words += pw
            buf = tail
            buf_words = t_words
        buf.append(s)
        buf_words += sw
    if buf:
        out.append(" ".join(buf).strip())
    return [c for c in out if c]


def chunk_pages(doc_id: str, pages: list[tuple[int, str, str, bool]]) -> list[models.Chunk]:
    """Produce Chunk rows for a document.

    `pages` is a list of (page_no, text, source_method, low_conf).
    Each page is split into sections, each section into sentence-window chunks.
    """
    rows: list[models.Chunk] = []
    for page_no, text, source_method, low_conf in pages:
        if not text or not text.strip():
            continue
        sections = _split_sections(text)
        for sec in sections:
            sec_text = text[sec.start : sec.end]
            sentences = _segment_sentences(sec_text)
            chunks = _window_chunks(sentences)
            for ch_text in chunks:
                token_count = max(int(len(ch_text.split()) * WORDS_PER_TOKEN), 1)
                rows.append(
                    models.Chunk(
                        doc_id=doc_id,
                        page_no=page_no,
                        section_path=sec.title,
                        text=ch_text,
                        gloss=None,  # filled by chunking/gloss.py if enabled
                        token_count=token_count,
                        source_method=source_method,
                        low_conf=low_conf,
                        bbox={},
                    )
                )
    return rows
