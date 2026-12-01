"""P1 域模型（对应 DATA-MODEL §4；P2 将增加 ParsedDocument/Section/Chunk 等）。

约定：
- 原始文件（PaperFile/blob）不可变；重命名只改展示名。
- 删除两段式：Paper.deleted_at 软删除 → purge 另行实现（P2+）。
- 元数据三组溯源字段：field_provenance / locked_fields / suggested_fields。
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import text as sa_text
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from pgvector.sqlalchemy import Vector

from app.core.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- workspace
class ResearchWorkspace(Base):
    __tablename__ = "research_workspace"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    topics: Mapped[list["ResearchTopic"]] = relationship(back_populates="workspace")


class ResearchTopic(Base):
    __tablename__ = "research_topic"
    __table_args__ = (UniqueConstraint("workspace_id", "name", name="uq_topic_ws_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("research_workspace.id"))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    color: Mapped[str | None] = mapped_column(String(16))
    sort_key: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    workspace: Mapped[ResearchWorkspace] = relationship(back_populates="topics")
    papers: Mapped[list["Paper"]] = relationship(
        secondary="paper_topic", back_populates="topics", viewonly=True
    )


class PaperTopic(Base):
    __tablename__ = "paper_topic"

    paper_id: Mapped[int] = mapped_column(ForeignKey("paper.id"), primary_key=True)
    topic_id: Mapped[int] = mapped_column(ForeignKey("research_topic.id"), primary_key=True)
    added_by: Mapped[str] = mapped_column(String(16), default="user")  # user | rule
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ---------------------------------------------------------------- paper
class Paper(Base):
    __tablename__ = "paper"
    __table_args__ = (
        Index("ix_paper_status", "status"),
        Index("ix_paper_deleted_at", "deleted_at"),
        # 标识符唯一性只约束"在库"论文（软删除行不占位，迁移 c47d1a92e3b8）
        Index("uq_paper_doi_live", "doi", unique=True,
              postgresql_where=sa_text("deleted_at IS NULL")),
        Index("uq_paper_arxiv_id_live", "arxiv_id", unique=True,
              postgresql_where=sa_text("deleted_at IS NULL")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("research_workspace.id"))
    display_title: Mapped[str] = mapped_column(String(600), default="未命名论文")
    status: Mapped[str] = mapped_column(String(24), default="unread")  # unread/skimming/deep_read/archived
    starred: Mapped[bool] = mapped_column(Boolean, default=False)
    doi: Mapped[str | None] = mapped_column(String(128))
    arxiv_id: Mapped[str | None] = mapped_column(String(64))
    language: Mapped[str | None] = mapped_column(String(8))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    versions: Mapped[list["DocumentVersion"]] = relationship(back_populates="paper")
    metadata_row: Mapped["PaperMetadata | None"] = relationship(
        back_populates="paper", uselist=False
    )
    topics: Mapped[list[ResearchTopic]] = relationship(
        secondary="paper_topic", back_populates="papers", viewonly=True
    )


class PaperFile(Base):
    """物理文件记录（不可变事实）。同一 sha256 只存一份 blob。"""

    __tablename__ = "paper_file"

    id: Mapped[int] = mapped_column(primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    original_filename: Mapped[str] = mapped_column(String(400))
    size_bytes: Mapped[int] = mapped_column(Integer)
    mime: Mapped[str] = mapped_column(String(100), default="application/pdf")
    page_count: Mapped[int | None] = mapped_column(Integer)
    has_text_layer: Mapped[bool | None] = mapped_column(Boolean)
    storage_path: Mapped[str] = mapped_column(String(400))  # 相对 data_dir
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DocumentVersion(Base):
    """论文的文件版本槽：v1 预印本 / v2 终稿 / 替换版。"""

    __tablename__ = "document_version"
    __table_args__ = (UniqueConstraint("paper_id", "version_no", name="uq_docver_no"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    paper_id: Mapped[int] = mapped_column(ForeignKey("paper.id"))
    version_no: Mapped[int] = mapped_column(Integer)
    label: Mapped[str | None] = mapped_column(String(200))
    paper_file_id: Mapped[int | None] = mapped_column(ForeignKey("paper_file.id"))
    is_current: Mapped[bool] = mapped_column(Boolean, default=False)
    origin: Mapped[str] = mapped_column(String(16), default="import")  # import | replace
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    paper: Mapped[Paper] = relationship(back_populates="versions")
    file: Mapped[PaperFile | None] = relationship()


class Tag(Base):
    __tablename__ = "tag"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PaperTag(Base):
    __tablename__ = "paper_tag"

    paper_id: Mapped[int] = mapped_column(ForeignKey("paper.id"), primary_key=True)
    tag_id: Mapped[int] = mapped_column(ForeignKey("tag.id"), primary_key=True)


class PaperMetadata(Base):
    """文献元数据。合并优先级：manual/locked > 高置信外部 > PDF 启发式。

    外部低置信命中只进 suggested_fields，永不直接覆盖。
    """

    __tablename__ = "paper_metadata"

    id: Mapped[int] = mapped_column(primary_key=True)
    paper_id: Mapped[int] = mapped_column(ForeignKey("paper.id"), unique=True)
    title: Mapped[str | None] = mapped_column(String(600))
    authors: Mapped[list | None] = mapped_column(JSON)          # [{name, affiliation?}]
    year: Mapped[int | None] = mapped_column(Integer)
    venue: Mapped[str | None] = mapped_column(String(400))
    venue_type: Mapped[str | None] = mapped_column(String(40))  # journal | conference | preprint | ...
    volume: Mapped[str | None] = mapped_column(String(40))
    issue: Mapped[str | None] = mapped_column(String(40))
    pages: Mapped[str | None] = mapped_column(String(40))
    abstract: Mapped[str | None] = mapped_column(Text)
    keywords: Mapped[list | None] = mapped_column(JSON)
    citation_count: Mapped[int | None] = mapped_column(Integer)  # 查不到= NULL，不填 0
    language: Mapped[str | None] = mapped_column(String(8))

    # --- 溯源三组 ---
    field_provenance: Mapped[dict] = mapped_column(JSON, default=dict)
    # {field: {source: crossref|arxiv|openalex|heuristic|manual, confidence: high|medium|low, fetched_at}}
    locked_fields: Mapped[list] = mapped_column(JSON, default=list)   # 用户锁定，外部永不覆盖
    suggested_fields: Mapped[dict] = mapped_column(JSON, default=dict)  # 低置信影子字段
    citation_history: Mapped[list] = mapped_column(JSON, default=list)  # [{value, fetched_at}]

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    paper: Mapped[Paper] = relationship(back_populates="metadata_row")


# ---------------------------------------------------------------- parsing (P2)
class ParsedDocument(Base):
    """解析版本（DATA-MODEL §4.6）：同一文件的每次解析=新版本，有且仅一个 is_active。"""

    __tablename__ = "parsed_document"
    __table_args__ = (Index("ix_parsed_file_active", "paper_file_id", "is_active"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    paper_file_id: Mapped[int] = mapped_column(ForeignKey("paper_file.id"))
    paper_id: Mapped[int] = mapped_column(ForeignKey("paper.id"))
    pipeline: Mapped[str] = mapped_column(String(60))          # pymupdf_fast | docling | mineru
    parser_version: Mapped[str] = mapped_column(String(40))
    config_hash: Mapped[str] = mapped_column(String(64), default="v1")
    status: Mapped[str] = mapped_column(String(16), default="done")  # running|done|failed
    quality_grade: Mapped[str] = mapped_column(String(16), default="low")  # high|low|failed
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    text_stats: Mapped[dict] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    superseded_by_id: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    sections: Mapped[list["PaperSection"]] = relationship(back_populates="parsed_document")
    chunks: Mapped[list["PaperChunk"]] = relationship(back_populates="parsed_document")


class PaperSection(Base):
    """章节树节点（启发式产出，inferred=True；允许人工修正）。"""

    __tablename__ = "paper_section"

    id: Mapped[int] = mapped_column(primary_key=True)
    parsed_document_id: Mapped[int] = mapped_column(ForeignKey("parsed_document.id"))
    parent_id: Mapped[int | None] = mapped_column(Integer)
    level: Mapped[int] = mapped_column(Integer, default=1)
    title: Mapped[str] = mapped_column(String(400))
    order_index: Mapped[int] = mapped_column(Integer, default=0)
    section_kind: Mapped[str | None] = mapped_column(String(40))  # abstract/introduction/methods/...
    page_start: Mapped[int] = mapped_column(Integer)
    page_end: Mapped[int] = mapped_column(Integer)
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)
    inferred: Mapped[bool] = mapped_column(Boolean, default=True)
    human_modified: Mapped[bool] = mapped_column(Boolean, default=False)

    parsed_document: Mapped[ParsedDocument] = relationship(back_populates="sections")


class PaperChunk(Base):
    """分块+检索索引单元：向量与 tsvector 同表同行（索引一致性，ARCHITECTURE R12）。"""

    __tablename__ = "paper_chunk"
    __table_args__ = (
        UniqueConstraint("parsed_document_id", "chunk_index", name="uq_chunk_index"),
        Index("ix_chunk_paper", "paper_id"),
        Index("ix_chunk_tsv", "tsv", postgresql_using="gin"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    parsed_document_id: Mapped[int] = mapped_column(ForeignKey("parsed_document.id"))
    paper_id: Mapped[int] = mapped_column(ForeignKey("paper.id"))
    section_id: Mapped[int | None] = mapped_column(ForeignKey("paper_section.id"))
    chunk_index: Mapped[int] = mapped_column(Integer)
    breadcrumb: Mapped[str] = mapped_column(String(600), default="")
    text: Mapped[str] = mapped_column(Text)
    token_count: Mapped[int] = mapped_column(Integer, default=0)
    page_start: Mapped[int] = mapped_column(Integer)
    page_end: Mapped[int] = mapped_column(Integer)
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)
    embedding: Mapped[list | None] = mapped_column(Vector(1024), nullable=True)
    tsv: Mapped[object | None] = mapped_column(TSVECTOR, nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(120))

    parsed_document: Mapped[ParsedDocument] = relationship(back_populates="chunks")


# ---------------------------------------------------------------- settings
class ReadingCard(Base):
    """Personal notes and AI drafts remain separate; evidence stores versioned snapshots."""
    __tablename__ = "reading_card"

    paper_id: Mapped[int] = mapped_column(ForeignKey("paper.id"), primary_key=True)
    notes: Mapped[dict] = mapped_column(JSON, default=dict)
    ai_drafts: Mapped[dict] = mapped_column(JSON, default=dict)
    ai_evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    review_date: Mapped[str | None] = mapped_column(String(10))
    revision: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AppSetting(Base):
    """运行时可调设置（key-value）。当前用于 chat_model / embedding_model 的激活值。"""

    __tablename__ = "app_setting"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class AnalysisRun(Base):
    __tablename__ = 'analysis_run'
    id: Mapped[int] = mapped_column(primary_key=True)
    primary_paper_id: Mapped[int] = mapped_column(ForeignKey('paper.id'), index=True)
    paper_ids: Mapped[list] = mapped_column(JSON, default=list)
    mode: Mapped[str] = mapped_column(String(24))
    question: Mapped[str] = mapped_column(Text, default='')
    cache_key: Mapped[str] = mapped_column(String(64), index=True)
    provider: Mapped[str] = mapped_column(String(100))
    model: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(32), default='running')
    answer: Mapped[str] = mapped_column(Text, default='')
    sources: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ResearchAnnotation(Base):
    __tablename__ = 'research_annotation'
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_paper_id: Mapped[int] = mapped_column(ForeignKey('paper.id'), index=True)
    source_paper_id: Mapped[int] = mapped_column(ForeignKey('paper.id'))
    paper_file_id: Mapped[int] = mapped_column(ForeignKey('paper_file.id'))
    page: Mapped[int] = mapped_column(Integer)
    quote: Mapped[str] = mapped_column(Text)
    rects: Mapped[list] = mapped_column(JSON, default=list)
    note: Mapped[str] = mapped_column(Text, default='')
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------- jobs
class ProcessingJob(Base):
    """后台任务：DB 队列 + 审计日志双重身份（ARCHITECTURE §3.1）。"""

    __tablename__ = "processing_job"
    __table_args__ = (Index("ix_job_status_queued", "status", "priority", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int | None] = mapped_column(ForeignKey("research_workspace.id"))
    job_type: Mapped[str] = mapped_column(String(40))  # metadata | ...
    entity_type: Mapped[str | None] = mapped_column(String(40))
    entity_id: Mapped[int | None] = mapped_column(Integer)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued/running/succeeded/failed/cancelled
    progress: Mapped[float] = mapped_column(Float, default=0.0)        # 0-100
    stage: Mapped[str | None] = mapped_column(String(200))
    error: Mapped[dict | None] = mapped_column(JSON)
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    depends_on_id: Mapped[int | None] = mapped_column(Integer)
    worker_pid: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
