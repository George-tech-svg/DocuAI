from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field


class LanguageRunCreate(BaseModel):
    mode: Literal['translate', 'summarise', 'both']
    simplify: bool = False
    notify_whatsapp: bool = False
    source_lang: Literal['auto', 'en', 'sw'] = 'auto'
    target_lang: Literal['en', 'sw']
    detail_level: Literal['short', 'medium', 'detailed'] = 'medium'
    document_id: UUID | None = None
    text: str | None = Field(default=None, min_length=1, max_length=100000)
    page_from: int | None = Field(default=None, ge=1)
    page_to: int | None = Field(default=None, ge=1)


class LanguageRunResponse(BaseModel):
    id: UUID
    document_id: UUID | None
    mode: str
    source_lang: str
    target_lang: str
    detail_level: str
    page_from: int | None
    page_to: int | None
    status: str
    progress: int
    result_text: str | None
    result_json: dict | None
    number_warnings: list[str]
    model: str | None
    created_at: datetime


class GlossaryInput(BaseModel):
    # Empty values are allowed while admins fill the four seeded placeholder
    # rows. The create endpoint still requires both terms.
    en: str = Field(max_length=240)
    sw: str = Field(max_length=240)
    domain: Literal['general', 'tax', 'legal', 'school', 'business'] = 'general'
    notes: str | None = Field(default=None, max_length=2000)
