"""Section-level diff between two memo versions."""
from __future__ import annotations

import re
from dataclasses import dataclass

from rapidfuzz.distance import Levenshtein

SECTION_HEAD_RE = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)


@dataclass
class SectionDiff:
    section: str
    before: str
    after: str
    edit_distance: float  # normalised 0..1, 0 = identical, 1 = totally rewritten
    changed: bool


def _split_sections(md: str) -> dict[str, str]:
    """Split a memo markdown into {section_name: body}. Robust to trailing whitespace."""
    matches = list(SECTION_HEAD_RE.finditer(md))
    if not matches:
        return {"body": md.strip()}
    out: dict[str, str] = {}
    for i, m in enumerate(matches):
        name = m.group(1).strip()
        body_start = m.end()
        body_end = matches[i + 1].start() if i + 1 < len(matches) else len(md)
        out[name] = md[body_start:body_end].strip()
    return out


def compute_section_diffs(before_md: str, after_md: str) -> list[SectionDiff]:
    before = _split_sections(before_md)
    after = _split_sections(after_md)
    sections = list(dict.fromkeys(list(before.keys()) + list(after.keys())))
    diffs: list[SectionDiff] = []
    for name in sections:
        b = before.get(name, "")
        a = after.get(name, "")
        denom = max(len(b), len(a), 1)
        dist = Levenshtein.distance(b, a) / denom
        diffs.append(
            SectionDiff(
                section=name,
                before=b,
                after=a,
                edit_distance=float(dist),
                changed=(b.strip() != a.strip()),
            )
        )
    return diffs
