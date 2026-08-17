from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


MEMO_SECTIONS = ["Parties", "Key Facts", "Timeline", "Issues", "Risks", "Recommendations"]


class DraftCreate(BaseModel):
    draft_type: str = "memo"
    doc_ids: list[str]
    title: str | None = None


class Citation(BaseModel):
    marker: str  # [doc:page:chunk]
    chunk_id: str
    doc_id: str
    page_no: int
    snippet: str = ""
    low_conf: bool = False


class MemoSection(BaseModel):
    name: str
    text: str
    citations: list[Citation] = Field(default_factory=list)
    applied_rules: list[str] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)


class DraftVersionOut(BaseModel):
    id: str
    version_no: int
    content_md: str
    sections: list[MemoSection] = Field(default_factory=list)
    applied_rules: list[dict[str, Any]] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    generated_by: str
    created_at: datetime


class DraftOut(BaseModel):
    id: str
    draft_type: str
    doc_ids: list[str]
    title: str | None = None
    current_version: DraftVersionOut | None = None
    created_at: datetime


class EvidenceItem(BaseModel):
    chunk_id: str
    doc_id: str
    filename: str
    page_no: int
    section_path: str
    text: str
    source_method: str
    low_conf: bool
    relevance: float = 0.0


class EvidenceOut(BaseModel):
    items: list[EvidenceItem]


class DraftEditIn(BaseModel):
    content_md: str
    sections: list[MemoSection] | None = None
