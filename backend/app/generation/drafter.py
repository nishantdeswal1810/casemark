"""Section-by-section grounded drafter."""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.executor import SectionEvidence, run_section_research
from app.agents.planner import MemoPlan, plan_memo
from app.config import settings
from app.db import models
from app.feedback.apply import gather_applicable_rules, gather_few_shots
from app.llm import get_llm
from app.schemas.drafts import MEMO_SECTIONS, Citation, MemoSection

from .citations import resolve_citations
from .postprocess import postprocess_section

logger = logging.getLogger(__name__)

PROMPTS_DIR = Path(__file__).parent / "prompts"
_env = Environment(
    loader=FileSystemLoader(str(PROMPTS_DIR)),
    autoescape=select_autoescape(default=False),
    trim_blocks=True,
    lstrip_blocks=True,
)

SECTION_GUIDANCE: dict[str, str] = {
    "Parties": "List each party with their role and any aliases. Aim for 60-120 words.",
    "Key Facts": "Aim for 4-8 bullet points covering the most important undisputed facts.",
    "Timeline": "Render as a chronological bullet list, ISO dates first when known.",
    "Issues": "Numbered list of distinct legal or factual issues raised by the documents.",
    "Risks": "Bullets with the risk first, then the supporting evidence. Be conservative.",
    "Recommendations": "3-5 short bullets of practical next steps strictly implied by the documents.",
}


def _chunk_index(section_evidences: list[SectionEvidence], filenames: dict[str, str]) -> dict[str, dict[str, Any]]:
    """Build a {chunk_id: {text, metadata, doc_id}} index across all sections."""
    idx: dict[str, dict[str, Any]] = {}
    for se in section_evidences:
        for e in se.evidence:
            cid = e["chunk_id"]
            if cid in idx:
                continue
            meta = dict(e.get("metadata") or {})
            meta.setdefault("filename", filenames.get(meta.get("doc_id"), meta.get("filename", "")))
            idx[cid] = {"text": e["text"], "metadata": meta, "doc_id": meta.get("doc_id")}
    return idx


def _evidence_for_prompt(se: SectionEvidence, filenames: dict[str, str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for c in se.evidence:
        meta = c.get("metadata") or {}
        out.append(
            {
                "chunk_id": c["chunk_id"],
                "doc_id": meta.get("doc_id"),
                "page_no": meta.get("page_no"),
                "filename": filenames.get(meta.get("doc_id"), meta.get("filename", "")),
                "low_conf": bool(meta.get("low_conf", False)),
                "text": c["text"][:1400],
            }
        )
    return out


async def _render_section(
    *,
    section: str,
    se: SectionEvidence,
    filenames: dict[str, str],
    style_rules: list[dict[str, Any]],
    examples: list[dict[str, Any]],
) -> str:
    template = _env.get_template("memo_section.j2")
    structured_json = json.dumps(se.structured, default=str, indent=2)
    task_text = (
        f"Write the body of the '{section}' section using only the EVIDENCE and STRUCTURED FACTS above. "
        "End every factual statement with one or more citation markers."
    )
    prompt = template.render(
        section=section,
        guidance=SECTION_GUIDANCE.get(section, ""),
        evidence=_evidence_for_prompt(se, filenames),
        structured_json=structured_json,
        style_rules=style_rules,
        examples=examples,
        task_text=task_text,
    )
    llm = get_llm()
    return await llm.text(
        prompt=prompt,
        system="You are a senior associate drafting a grounded internal case memo. Be precise.",
        model=settings.gemini_drafter_model,
        temperature=0.2,
        max_output_tokens=2048,
    )


async def generate_memo(
    *,
    session: AsyncSession,
    draft: models.Draft,
    doc_briefs: list[dict[str, Any]],
) -> tuple[str, list[MemoSection], list[Citation], list[dict[str, Any]], dict[str, Any]]:
    """Top-level drafting entry point.

    Returns (markdown, MemoSection objects, all citations, applied_rules_summary, metrics).
    """
    t_start = time.perf_counter()
    plan: MemoPlan = await plan_memo(doc_briefs)

    filenames: dict[str, str] = {b["id"]: b["filename"] for b in doc_briefs}
    doc_ids = list(filenames.keys())

    section_evidences: list[SectionEvidence] = []
    for sec_plan in plan.sections:
        se = await run_section_research(session=session, section_plan=sec_plan, doc_ids=doc_ids)
        section_evidences.append(se)

    chunk_idx = _chunk_index(section_evidences, filenames)

    sections_out: list[MemoSection] = []
    all_applied_rules: list[dict[str, Any]] = []
    overall_audit: list[dict[str, Any]] = []
    for se in section_evidences:
        rules = await gather_applicable_rules(session=session, draft_type=draft.draft_type, section=se.section)
        few_shots = await gather_few_shots(
            session=session,
            draft_type=draft.draft_type,
            section=se.section,
            query_text=" ".join(s for s in [se.section] + list((se.structured or {}).keys())),
        )
        rule_payload = [{"rule_type": r.rule_type, "instruction": r.instruction, "pattern": r.pattern} for r in rules]
        all_applied_rules.extend(
            [{"id": r.id, "rule_type": r.rule_type, "section": se.section, "instruction": r.instruction} for r in rules]
        )
        try:
            raw = await _render_section(
                section=se.section,
                se=se,
                filenames=filenames,
                style_rules=rule_payload,
                examples=[{"original": x.original, "edited": x.edited} for x in few_shots],
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("section render failed for %s: %s", se.section, exc)
            raw = f"_Section '{se.section}' could not be generated: {exc}._"
        cleaned, audit = await postprocess_section(
            section_text=raw, doc_ids=doc_ids, chunk_index=chunk_idx
        )
        overall_audit.extend([{"section": se.section, **a} for a in audit])

        cits = resolve_citations(cleaned, chunk_idx)
        sections_out.append(
            MemoSection(
                name=se.section,
                text=cleaned,
                citations=cits,
                applied_rules=[r.id for r in rules],
                metrics={
                    "evidence_count": len(se.evidence),
                    "citation_count": len(cits),
                    "audit_drops": len(audit),
                    "queries": se.queries,
                },
            )
        )

    md_parts: list[str] = ["# Internal Case Memo\n"]
    for sec in sections_out:
        md_parts.append(f"## {sec.name}\n\n{sec.text}\n")
    md = "\n".join(md_parts)

    all_cits: list[Citation] = []
    seen: set[str] = set()
    for sec in sections_out:
        for c in sec.citations:
            if c.chunk_id not in seen:
                seen.add(c.chunk_id)
                all_cits.append(c)

    total_claims = sum(s.metrics.get("citation_count", 0) + s.metrics.get("audit_drops", 0) for s in sections_out)
    supported = sum(s.metrics.get("citation_count", 0) for s in sections_out)
    groundedness = (supported / total_claims) if total_claims else 1.0

    metrics = {
        "duration_ms": (time.perf_counter() - t_start) * 1000,
        "total_evidence_chunks": sum(len(se.evidence) for se in section_evidences),
        "total_audit_drops": len(overall_audit),
        "groundedness": groundedness,
        "audit": overall_audit[:50],
        "applied_rule_count": len(all_applied_rules),
    }

    return md, sections_out, all_cits, all_applied_rules, metrics
