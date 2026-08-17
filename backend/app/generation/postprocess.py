"""Postprocess a section draft: split into claim sentences, run cite_check on each.

Sentences without supporting evidence are either re-grounded (one retry via a refined query) or
stripped to an audit log entry. The audit list is attached to the section metrics.
"""
from __future__ import annotations

import logging
import re
from typing import Any

import pysbd

from app.agents.cite_check import cite_check
from app.retrieval import hybrid_search

from .citations import MARKER_RE

logger = logging.getLogger(__name__)

# A "factual sentence" is one that contains a noun/number/proper noun cue. We treat anything that
# isn't pure connective tissue as factual to be safe.
_NUMERIC_RE = re.compile(r"\b\d{1,4}([./-]\d{1,4}){0,2}\b")
_NAME_RE = re.compile(r"\b[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+)+\b")


def _is_factual(sentence: str) -> bool:
    s = sentence.strip()
    if len(s) < 12:
        return False
    if _NUMERIC_RE.search(s):
        return True
    if _NAME_RE.search(s):
        return True
    # Plain rule of thumb: if it has more than 6 words and isn't purely transitional, treat as factual.
    return len(s.split()) > 6


def _split_sentences(text: str) -> list[str]:
    seg = pysbd.Segmenter(language="en", clean=False)
    return [s for s in seg.segment(text) if s.strip()]


def _strip_incomplete_markers(text: str) -> str:
    """Drop any '[doc:...' fragment without a matching closing ']'.

    The drafter LLM sometimes hits max_output_tokens mid-marker. If we leave the broken
    fragment in place, the postprocess re-grounding adds a second marker right next to it
    and the final output reads like '[doc:abc:p1:part [doc:abc:p1:partfullid]'.
    """
    out: list[str] = []
    i = 0
    while i < len(text):
        if text.startswith("[doc:", i):
            end = text.find("]", i)
            next_open = text.find("[doc:", i + 1)
            # If no close at all, or another marker opens before this one closes, drop this one.
            if end < 0 or (next_open != -1 and next_open < end):
                stop = i + 5
                while stop < len(text) and text[stop] not in " \t\n.,;)([":
                    stop += 1
                i = stop
                continue
        out.append(text[i])
        i += 1
    return "".join(out)


async def postprocess_section(
    *,
    section_text: str,
    doc_ids: list[str],
    chunk_index: dict[str, dict[str, Any]],
) -> tuple[str, list[dict[str, Any]]]:
    """Walk through `section_text` sentence by sentence.

    For each factual sentence:
      - resolve cited chunks via marker; if none, treat as unsupported.
      - run cite_check against cited chunks (or top-3 from a refining hybrid_search if no marker).
      - on unsupported, run one regrounding retry; if still unsupported, strip + audit.
    """
    audit: list[dict[str, Any]] = []
    rebuilt: list[str] = []
    # Drop any incomplete '[doc:...' fragments the LLM left behind when it ran out of tokens.
    section_text = _strip_incomplete_markers(section_text)
    sentences = _split_sentences(section_text)
    for sent in sentences:
        if not _is_factual(sent):
            rebuilt.append(sent)
            continue

        marker_matches = list(MARKER_RE.finditer(sent))
        if marker_matches:
            cands = []
            for m in marker_matches:
                cid = m.group(3)
                info = chunk_index.get(cid)
                if info:
                    cands.append({"chunk_id": cid, "text": info["text"], "metadata": info.get("metadata", {})})
            if not cands:
                audit.append({"sentence": sent, "reason": "unknown_marker"})
                continue
            res = await cite_check(sent, cands)
            if res.supported:
                rebuilt.append(sent)
            else:
                # one retry: refine query with the sentence stripped of markers
                clean = MARKER_RE.sub("", sent).strip()
                retry_hits = await hybrid_search(clean, k=6, doc_ids=doc_ids, rerank_k=3)
                retry_cands = [
                    {"chunk_id": h["chunk_id"], "text": h["text"], "metadata": h.get("metadata", {})}
                    for h in retry_hits
                ]
                res2 = await cite_check(clean, retry_cands)
                if res2.supported and res2.supporting_chunk_ids:
                    # attach a supporting marker so the citation is recoverable
                    cid = res2.supporting_chunk_ids[0]
                    info = chunk_index.get(cid) or next(
                        (
                            {"text": h["text"], "metadata": h.get("metadata", {}), "doc_id": h.get("metadata", {}).get("doc_id")}
                            for h in retry_hits
                            if h["chunk_id"] == cid
                        ),
                        None,
                    )
                    if info is None:
                        audit.append({"sentence": sent, "reason": "regrounded_but_meta_missing"})
                        continue
                    meta = info.get("metadata") or {}
                    new_marker = f"[doc:{info.get('doc_id') or meta.get('doc_id')}:p{meta.get('page_no')}:{cid}]"
                    rebuilt.append(f"{clean} {new_marker}")
                    # update local chunk_index so resolve_citations picks it up later
                    if cid not in chunk_index:
                        chunk_index[cid] = {"text": info["text"], "metadata": meta, "doc_id": info.get("doc_id") or meta.get("doc_id")}
                else:
                    audit.append({"sentence": sent, "reason": "unsupported_after_retry"})
        else:
            # No marker: see if we can ground it.
            retry_hits = await hybrid_search(sent, k=6, doc_ids=doc_ids, rerank_k=3)
            retry_cands = [
                {"chunk_id": h["chunk_id"], "text": h["text"], "metadata": h.get("metadata", {})}
                for h in retry_hits
            ]
            res = await cite_check(sent, retry_cands)
            if res.supported and res.supporting_chunk_ids:
                cid = res.supporting_chunk_ids[0]
                info = next((h for h in retry_hits if h["chunk_id"] == cid), None)
                meta = (info or {}).get("metadata", {}) if info else {}
                new_marker = f"[doc:{meta.get('doc_id')}:p{meta.get('page_no')}:{cid}]"
                rebuilt.append(f"{sent.rstrip(' .')} {new_marker}.")
                if cid not in chunk_index and info:
                    chunk_index[cid] = {"text": info["text"], "metadata": meta, "doc_id": meta.get("doc_id")}
            else:
                audit.append({"sentence": sent, "reason": "no_marker_unsupported"})

    cleaned = " ".join(rebuilt).strip()
    return cleaned, audit
