"""Planner: decompose a memo draft task into per-section sub-questions."""
from __future__ import annotations

import logging

from pydantic import BaseModel, Field

from app.config import settings
from app.llm import get_llm
from app.schemas.drafts import MEMO_SECTIONS

logger = logging.getLogger(__name__)


class SectionPlan(BaseModel):
    section: str = Field(description="Section name from the memo template")
    sub_questions: list[str] = Field(description="Concrete questions whose answers populate this section")
    required_fields: list[str] = Field(
        default_factory=list,
        description="Structured fields needed for this section, e.g. ['parties', 'dates']",
    )


class MemoPlan(BaseModel):
    sections: list[SectionPlan]


SYSTEM = (
    "You are a senior legal associate planning an internal case memo. "
    "Given a brief description of available documents, produce sub-questions per memo section that, "
    "when answered from the documents, would yield a useful first-pass memo. "
    "Sub-questions must be answerable from documents, not speculative."
)


def _default_plan() -> MemoPlan:
    """Conservative fallback if the LLM call fails — guarantees the pipeline keeps moving."""
    presets: dict[str, list[str]] = {
        "Parties": [
            "Who are the named parties and their roles?",
            "Are there counterparties, witnesses, or third parties referenced?",
        ],
        "Key Facts": [
            "What is the underlying transaction or dispute?",
            "What are the most important facts stated in the documents?",
            "What obligations or rights are described?",
        ],
        "Timeline": [
            "What dates appear in the documents and what events do they mark?",
            "Is there a sequence of notices, breaches, or filings?",
        ],
        "Issues": [
            "What legal or factual issues are raised across the documents?",
            "What ambiguities or open questions exist?",
        ],
        "Risks": [
            "What risks or exposures are identifiable from the documents?",
            "Are there deadlines, penalty clauses, or liability provisions?",
        ],
        "Recommendations": [
            "What next steps does the document set imply (responses, filings, fact development)?",
        ],
    }
    fields_map = {
        "Parties": ["parties"],
        "Key Facts": ["summary", "clause_spans"],
        "Timeline": ["dates"],
        "Issues": ["clause_spans"],
        "Risks": ["clause_spans", "monetary_amounts"],
        "Recommendations": [],
    }
    return MemoPlan(
        sections=[
            SectionPlan(section=s, sub_questions=presets[s], required_fields=fields_map.get(s, []))
            for s in MEMO_SECTIONS
        ]
    )


async def plan_memo(doc_briefs: list[dict]) -> MemoPlan:
    """`doc_briefs` is a list of {filename, doc_type, summary, page_count}. Returns the per-section plan."""
    llm = get_llm()
    bullets = "\n".join(
        f"- {d.get('filename')} (type: {d.get('doc_type','other')}; pages: {d.get('page_count')}): "
        f"{(d.get('summary') or '')[:280]}"
        for d in doc_briefs
    )
    prompt = (
        "Available documents:\n"
        f"{bullets}\n\n"
        f"Produce a plan with these sections (in order): {', '.join(MEMO_SECTIONS)}.\n"
        "For each section, list 1-4 sub-questions a paralegal would answer from these documents, plus the "
        "structured fields you'd want at hand (any of: parties, dates, monetary_amounts, clause_spans, "
        "jurisdictions, summary).\n"
    )
    try:
        out = await llm.structured(prompt=prompt, schema=MemoPlan, system=SYSTEM,
                                   model=settings.gemini_planner_model)
        if isinstance(out, MemoPlan):
            return _ensure_sections(out)
        if isinstance(out, dict):
            return _ensure_sections(MemoPlan.model_validate(out))
        return _default_plan()
    except Exception as exc:  # noqa: BLE001
        logger.exception("planner failed: %s — using default plan", exc)
        return _default_plan()


def _ensure_sections(plan: MemoPlan) -> MemoPlan:
    """Guarantee all canonical memo sections exist, in canonical order."""
    by_name = {s.section: s for s in plan.sections}
    fallback = _default_plan()
    ordered: list[SectionPlan] = []
    for canonical in MEMO_SECTIONS:
        match = by_name.get(canonical)
        if match is None:
            # try case-insensitive match
            for k, v in by_name.items():
                if k.strip().lower() == canonical.lower():
                    match = v
                    break
        if match is None:
            match = next((s for s in fallback.sections if s.section == canonical), None)
        if match is not None:
            ordered.append(match)
    return MemoPlan(sections=ordered or fallback.sections)
