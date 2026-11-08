"""documents 模块的 API schema（Pydantic v2）。"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ImportItemReport(BaseModel):
    filename: str
    kind: str  # imported | duplicate_file | failed | new_version | invalid_identifier
    paper_id: int | None = None
    message: str | None = None


class ImportReport(BaseModel):
    items: list[ImportItemReport]
    imported: int
    duplicates: int
    failed: int


class TopicBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    color: str | None = None


class TagBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str


class FileVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    version_no: int
    label: str | None
    is_current: bool
    origin: str
    paper_file_id: int | None
    original_filename: str | None = None
    sha256: str | None = None
    size_bytes: int | None = None
    page_count: int | None = None
    has_text_layer: bool | None = None


class PaperOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    display_title: str
    status: str
    starred: bool
    doi: str | None
    arxiv_id: str | None
    language: str | None
    deleted_at: datetime | None
    created_at: datetime
    updated_at: datetime
    topics: list[TopicBrief] = []
    tags: list[TagBrief] = []
    has_file: bool = False
    year: int | None = None
    venue: str | None = None


class PaperDetail(PaperOut):
    versions: list[FileVersionOut] = []
    metadata_row: dict | None = None


class PaperUpdate(BaseModel):
    display_title: str | None = None
    status: str | None = None
    starred: bool | None = None


class MetadataUpdate(BaseModel):
    """人工修正元数据：字段写入即 source=manual 并锁定。"""

    title: str | None = None
    authors: list[dict] | None = None
    year: int | None = None
    venue: str | None = None
    abstract: str | None = None
    keywords: list[str] | None = None


class SuggestedAction(BaseModel):
    action: str  # accept | reject
