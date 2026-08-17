from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class DocumentOut(BaseModel):
    id: str
    filename: str
    mime: str
    status: str
    stage: str
    doc_type: str | None = None
    page_count: int
    low_conf_pages: int
    error: str | None = None
    created_at: datetime

    class Config:
        from_attributes = True


class PageOut(BaseModel):
    page_no: int
    text: str
    source_method: str
    confidence: float
    low_confidence: bool

    class Config:
        from_attributes = True


class ExtractedFieldOut(BaseModel):
    field_name: str
    value: Any
    confidence: float

    class Config:
        from_attributes = True


class DocumentDetail(DocumentOut):
    pages: list[PageOut] = []
    fields: list[ExtractedFieldOut] = []
