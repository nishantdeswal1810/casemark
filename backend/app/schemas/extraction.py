from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Party(BaseModel):
    name: str = Field(description="Full name of the party as it appears in the document")
    role: str | None = Field(default=None, description="e.g. plaintiff, defendant, counterparty, lessor, lessee")
    aliases: list[str] = Field(default_factory=list)


class DateRef(BaseModel):
    iso_date: str | None = Field(default=None, description="ISO 8601 if resolvable, else null")
    raw: str
    label: str | None = Field(default=None, description="What this date refers to, e.g. 'incident', 'execution', 'notice'")


class MonetaryAmount(BaseModel):
    amount: float
    currency: str = "USD"
    label: str | None = None
    raw: str


class ClauseSpan(BaseModel):
    title: str
    summary: str
    page_no: int | None = None


DocType = Literal["complaint", "contract", "notice", "affidavit", "exhibit", "memo", "nda", "settlement", "other"]


class ExtractedFields(BaseModel):
    doc_type: DocType = "other"
    parties: list[Party] = Field(default_factory=list)
    dates: list[DateRef] = Field(default_factory=list)
    monetary_amounts: list[MonetaryAmount] = Field(default_factory=list)
    jurisdictions: list[str] = Field(default_factory=list)
    clause_spans: list[ClauseSpan] = Field(default_factory=list)
    summary: str = Field(default="", description="2-3 sentence neutral description of what the document is")
