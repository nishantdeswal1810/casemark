from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    """Timezone-aware UTC `now`. Storing aware datetimes means Pydantic serialises them
    with an explicit `+00:00` offset, so JavaScript on the frontend doesn't misinterpret
    them as local time (which was causing "5h ago" in IST for docs created seconds before)."""
    return datetime.now(timezone.utc)


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    filename: Mapped[str] = mapped_column(String, nullable=False)
    mime: Mapped[str] = mapped_column(String, default="application/octet-stream")
    status: Mapped[str] = mapped_column(String, default="queued")  # queued|extracting|ocr|indexing|done|failed
    stage: Mapped[str] = mapped_column(String, default="queued")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    doc_type: Mapped[str | None] = mapped_column(String, nullable=True)
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    low_conf_pages: Mapped[int] = mapped_column(Integer, default=0)
    file_path: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    pages: Mapped[list[Page]] = relationship(back_populates="document", cascade="all, delete-orphan")
    chunks: Mapped[list[Chunk]] = relationship(back_populates="document", cascade="all, delete-orphan")
    fields: Mapped[list[ExtractedField]] = relationship(back_populates="document", cascade="all, delete-orphan")


class Page(Base):
    __tablename__ = "pages"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    doc_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page_no: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, default="")
    source_method: Mapped[str] = mapped_column(String, default="pdf_text")  # pdf_text|tesseract|gemini_vision|docx|image|text
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    low_confidence: Mapped[bool] = mapped_column(Boolean, default=False)
    bboxes: Mapped[Any] = mapped_column(JSON, default=list)

    document: Mapped[Document] = relationship(back_populates="pages")


class ExtractedField(Base):
    __tablename__ = "extracted_fields"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    doc_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    field_name: Mapped[str] = mapped_column(String, index=True)
    value: Mapped[Any] = mapped_column(JSON)
    confidence: Mapped[float] = mapped_column(Float, default=1.0)

    document: Mapped[Document] = relationship(back_populates="fields")


class Chunk(Base):
    __tablename__ = "chunks"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    doc_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page_no: Mapped[int] = mapped_column(Integer)
    section_path: Mapped[str] = mapped_column(String, default="")
    text: Mapped[str] = mapped_column(Text)
    gloss: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_count: Mapped[int] = mapped_column(Integer, default=0)
    source_method: Mapped[str] = mapped_column(String, default="pdf_text")
    low_conf: Mapped[bool] = mapped_column(Boolean, default=False)
    bbox: Mapped[Any] = mapped_column(JSON, default=dict)

    document: Mapped[Document] = relationship(back_populates="chunks")


class Draft(Base):
    __tablename__ = "drafts"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    draft_type: Mapped[str] = mapped_column(String, default="memo")
    doc_ids: Mapped[Any] = mapped_column(JSON, default=list)
    current_version_id: Mapped[str | None] = mapped_column(String, nullable=True)
    title: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    versions: Mapped[list[DraftVersion]] = relationship(
        back_populates="draft", cascade="all, delete-orphan", foreign_keys="DraftVersion.draft_id"
    )


class DraftVersion(Base):
    __tablename__ = "draft_versions"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    draft_id: Mapped[str] = mapped_column(ForeignKey("drafts.id", ondelete="CASCADE"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    content_md: Mapped[str] = mapped_column(Text)
    sections: Mapped[Any] = mapped_column(JSON, default=dict)  # {section_name: {text, citations:[ids], applied_rules:[...]}}
    citations: Mapped[Any] = mapped_column(JSON, default=list)  # [{marker, chunk_id, doc_id, page_no}]
    applied_rules: Mapped[Any] = mapped_column(JSON, default=list)
    generated_by: Mapped[str] = mapped_column(String, default="agent")  # agent|operator
    metrics: Mapped[Any] = mapped_column(JSON, default=dict)  # latency, claim counts, groundedness
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    draft: Mapped[Draft] = relationship(back_populates="versions", foreign_keys=[draft_id])


class Edit(Base):
    __tablename__ = "edits"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    draft_id: Mapped[str] = mapped_column(ForeignKey("drafts.id", ondelete="CASCADE"), index=True)
    from_version_id: Mapped[str] = mapped_column(String)
    to_version_id: Mapped[str] = mapped_column(String)
    section: Mapped[str] = mapped_column(String)
    before: Mapped[str] = mapped_column(Text)
    after: Mapped[str] = mapped_column(Text)
    edit_type: Mapped[str] = mapped_column(String, default="unknown")  # tone|terminology|factual|structural|citation
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    edit_distance: Mapped[float] = mapped_column(Float, default=0.0)
    classified_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class PlaybookRule(Base):
    __tablename__ = "playbook_rules"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    scope: Mapped[Any] = mapped_column(JSON, default=dict)  # {draft_type, section?, doc_type?}
    rule_type: Mapped[str] = mapped_column(String)  # terminology|structural|citation|tone
    pattern: Mapped[str] = mapped_column(Text)  # human-readable summary
    instruction: Mapped[str] = mapped_column(Text)  # what to do in the next prompt
    examples: Mapped[Any] = mapped_column(JSON, default=list)
    support_count: Mapped[int] = mapped_column(Integer, default=1)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class FewShotExample(Base):
    __tablename__ = "few_shot_examples"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    draft_type: Mapped[str] = mapped_column(String)
    section: Mapped[str] = mapped_column(String)
    original: Mapped[str] = mapped_column(Text)
    edited: Mapped[str] = mapped_column(Text)
    embedding: Mapped[Any] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class EvalRun(Base):
    __tablename__ = "eval_runs"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    stage: Mapped[str] = mapped_column(String)  # ingestion|extraction|retrieval|generation|feedback|all
    dataset: Mapped[str] = mapped_column(String, default="default")
    started_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    summary: Mapped[Any] = mapped_column(JSON, default=dict)


class EvalMetric(Base):
    __tablename__ = "eval_metrics"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(ForeignKey("eval_runs.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String, index=True)
    metric_name: Mapped[str] = mapped_column(String, index=True)
    value: Mapped[float] = mapped_column(Float)
    dims: Mapped[Any] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)


class StageEvent(Base):
    """Lightweight per-doc pipeline events used to drive the SSE status stream and per-stage latency metrics."""

    __tablename__ = "stage_events"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    doc_id: Mapped[str] = mapped_column(String, index=True)
    stage: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String)  # start|end|error
    detail: Mapped[Any] = mapped_column(JSON, default=dict)
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
