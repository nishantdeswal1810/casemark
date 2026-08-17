"""Mine reusable patterns from classified edits.

This converts each (before, after, edit_type) into one or more candidate playbook rules and
few-shot examples. Rules accumulate `support_count` over time; only those above the support &
confidence thresholds are applied to future drafts.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from rapidfuzz import fuzz

from .classifier import ClassifiedEdit
from .differ import SectionDiff

logger = logging.getLogger(__name__)


@dataclass
class CandidateRule:
    rule_type: str  # tone|terminology|structural|citation
    pattern: str
    instruction: str
    scope: dict[str, Any]
    example: dict[str, str]  # {original, edited}


_WORD = re.compile(r"\b[A-Za-z][A-Za-z'\-]+\b")


def _terminology_substitutions(before: str, after: str) -> list[tuple[str, str]]:
    """Find candidate token-bigram substitutions.

    Approach: scan before-tokens and after-tokens; when consecutive 1-3 word spans differ but
    surrounding context is similar, take them as a substitution pair. Cheap and good enough as a
    proposal step — confidence comes from repeated support across submissions.
    """
    b_tokens = _WORD.findall(before)
    a_tokens = _WORD.findall(after)
    if not b_tokens or not a_tokens:
        return []
    pairs: list[tuple[str, str]] = []
    # Use 3-gram comparison; for each before 3-gram, find best matching after 3-gram and emit the diff.
    def grams(toks: list[str], n: int) -> list[str]:
        return [" ".join(toks[i : i + n]) for i in range(len(toks) - n + 1)]

    b3 = grams(b_tokens, 3)
    a3 = grams(a_tokens, 3)
    for bg in b3:
        best = None
        best_score = 0
        for ag in a3:
            sc = fuzz.token_set_ratio(bg, ag)
            if sc > best_score:
                best_score = sc
                best = ag
        if best and 50 < best_score < 100:
            # Find the differing word
            bset = bg.split()
            aset = best.split()
            common = set(bset) & set(aset)
            bdiff = [w for w in bset if w not in common]
            adiff = [w for w in aset if w not in common]
            if bdiff and adiff and " ".join(bdiff).lower() != " ".join(adiff).lower():
                pairs.append((" ".join(bdiff), " ".join(adiff)))
    # de-dup
    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str]] = []
    for p in pairs:
        if p in seen:
            continue
        seen.add(p)
        out.append(p)
    return out[:5]


def _detect_structural(before: str, after: str) -> str | None:
    b_bullets = sum(1 for line in before.splitlines() if line.lstrip().startswith(("-", "*", "1.")))
    a_bullets = sum(1 for line in after.splitlines() if line.lstrip().startswith(("-", "*", "1.")))
    if a_bullets >= b_bullets + 2:
        return "Prefer bullet lists in this section over prose."
    if b_bullets >= a_bullets + 2:
        return "Prefer prose paragraphs over bullet lists in this section."
    if len(after) < 0.6 * max(len(before), 1):
        return "Tighten this section — operators preferred shorter wording."
    if len(after) > 1.5 * max(len(before), 1):
        return "Expand this section — operators preferred more detail."
    return None


def mine_patterns(
    *,
    draft_type: str,
    doc_type: str | None,
    classified: list[tuple[str, ClassifiedEdit]],
    diffs: list[SectionDiff],
) -> tuple[list[CandidateRule], list[dict[str, Any]]]:
    """Produce candidate rules + few-shot examples for storage.

    `classified` is the output of feedback.classifier.classify_edits.
    Returns (candidate_rules, few_shot_examples).
    """
    diffs_by_section = {d.section: d for d in diffs}
    rules: list[CandidateRule] = []
    few_shots: list[dict[str, Any]] = []

    for section, ce in classified:
        d = diffs_by_section.get(section)
        if d is None or not d.changed:
            continue

        scope = {"draft_type": draft_type, "section": section}
        if doc_type:
            scope["doc_type"] = doc_type

        if ce.edit_type == "terminology":
            for b_term, a_term in _terminology_substitutions(d.before, d.after):
                rules.append(
                    CandidateRule(
                        rule_type="terminology",
                        pattern=f"'{b_term}' -> '{a_term}'",
                        instruction=f"Use '{a_term}' instead of '{b_term}' in this section.",
                        scope=scope,
                        example={"original": d.before[:600], "edited": d.after[:600]},
                    )
                )
            if ce.candidate_rule:
                rules.append(
                    CandidateRule(
                        rule_type="terminology",
                        pattern=ce.candidate_rule[:140],
                        instruction=ce.candidate_rule,
                        scope=scope,
                        example={"original": d.before[:600], "edited": d.after[:600]},
                    )
                )

        elif ce.edit_type == "structural":
            inst = _detect_structural(d.before, d.after) or ce.candidate_rule
            if inst:
                rules.append(
                    CandidateRule(
                        rule_type="structural",
                        pattern=inst[:140],
                        instruction=inst,
                        scope=scope,
                        example={"original": d.before[:600], "edited": d.after[:600]},
                    )
                )

        elif ce.edit_type == "tone":
            if ce.candidate_rule:
                rules.append(
                    CandidateRule(
                        rule_type="tone",
                        pattern=ce.candidate_rule[:140],
                        instruction=ce.candidate_rule,
                        scope=scope,
                        example={"original": d.before[:600], "edited": d.after[:600]},
                    )
                )

        elif ce.edit_type == "citation":
            inst = (
                ce.candidate_rule
                or "Always include explicit citation markers for factual statements in this section."
            )
            rules.append(
                CandidateRule(
                    rule_type="citation",
                    pattern=inst[:140],
                    instruction=inst,
                    scope=scope,
                    example={"original": d.before[:600], "edited": d.after[:600]},
                )
            )
        # factual edits don't produce rules — they're a retrieval signal, logged via metrics.

        # Always retain the edit as a few-shot for similarity-based application later.
        few_shots.append(
            {
                "draft_type": draft_type,
                "section": section,
                "original": d.before[:1200],
                "edited": d.after[:1200],
            }
        )
    return rules, few_shots
