"""Citation marker parsing and resolution.

Marker form is `[doc:<doc_id>:p<page_no>:<chunk_id>]`. Generation prompts use a compact form
the model can emit reliably; we normalise on the way out.
"""
from __future__ import annotations

import re
from typing import Any

from app.schemas.drafts import Citation

# Accept both verbose and compact forms.
MARKER_RE = re.compile(r"\[doc:([A-Za-z0-9_\-]+)(?::p(\d+))?:([A-Za-z0-9_\-]+)\]")


def parse_markers(text: str) -> list[tuple[str, str, int | None, str]]:
    """Return list of (marker_str, doc_id, page_no_or_None, chunk_id)."""
    out: list[tuple[str, str, int | None, str]] = []
    for m in MARKER_RE.finditer(text):
        page = int(m.group(2)) if m.group(2) else None
        out.append((m.group(0), m.group(1), page, m.group(3)))
    return out


def resolve_citations(text: str, chunk_index: dict[str, dict[str, Any]]) -> list[Citation]:
    """Look up each marker against the chunk index and return Citation objects."""
    cits: list[Citation] = []
    seen: set[tuple[str, str]] = set()
    for marker, doc_id, page, chunk_id in parse_markers(text):
        info = chunk_index.get(chunk_id)
        if not info:
            continue
        key = (doc_id, chunk_id)
        if key in seen:
            continue
        seen.add(key)
        meta = info.get("metadata") or {}
        cits.append(
            Citation(
                marker=marker,
                chunk_id=chunk_id,
                doc_id=info.get("doc_id") or meta.get("doc_id") or doc_id,
                page_no=page or int(meta.get("page_no") or 0),
                snippet=(info.get("text") or "")[:300],
                low_conf=bool(meta.get("low_conf", False)),
            )
        )
    return cits
