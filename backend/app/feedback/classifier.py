"""Classify an edit as tone|terminology|factual|structural|citation, with a short rationale."""
from __future__ import annotations

import logging
from typing import Literal

from pydantic import BaseModel, Field

from app.config import settings
from app.llm import get_llm

logger = logging.getLogger(__name__)

EditType = Literal["tone", "terminology", "factual", "structural", "citation", "noop"]


class ClassifiedEdit(BaseModel):
    edit_type: EditType = "noop"
    rationale: str = Field(default="", description="Why this label fits, one sentence")
    candidate_rule: str = Field(default="", description="Short transferable instruction to apply next time, or '' ")


SYSTEM = (
    "You classify operator edits to a legal memo draft. Choose the SINGLE best label.\n"
    "Definitions:\n"
    " - tone: register/voice/hedging-strength changes (no facts touched)\n"
    " - terminology: word/phrase substitutions ('other party' -> 'Counterparty')\n"
    " - factual: numbers, names, dates, or claims changed\n"
    " - structural: bullets<->prose, headers re-ordered, length tightened\n"
    " - citation: citation marker added, fixed, removed\n"
    " - noop: cosmetic/whitespace only\n"
    "Be concise. Always include a 'candidate_rule' phrased as an instruction starting with a verb."
)


async def classify_edits(diffs) -> list[tuple[str, ClassifiedEdit]]:
    """diffs: iterable of SectionDiff. Returns [(section, classification)] for changed sections."""
    llm = get_llm()
    results: list[tuple[str, ClassifiedEdit]] = []
    for d in diffs:
        if not d.changed:
            continue
        prompt = (
            f"SECTION: {d.section}\n\n"
            f"BEFORE:\n{d.before}\n\n"
            f"AFTER:\n{d.after}\n\n"
            "Return JSON only."
        )
        try:
            out = await llm.structured(
                prompt=prompt,
                schema=ClassifiedEdit,
                system=SYSTEM,
                model=settings.gemini_flash_model,
                temperature=0.0,
            )
            ce = out if isinstance(out, ClassifiedEdit) else ClassifiedEdit.model_validate(out)
        except Exception as exc:  # noqa: BLE001
            logger.warning("edit classifier failed for %s: %s", d.section, exc)
            ce = ClassifiedEdit(edit_type="noop", rationale=f"classifier_failed:{exc}")
        results.append((d.section, ce))
    return results
