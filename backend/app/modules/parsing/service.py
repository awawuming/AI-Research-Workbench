"""解析服务（ARCHITECTURE 模块 3）：编排 PyMuPDF 快速层，产出 ParsedDocument 版本链。

只写 derived 数据（ParsedDocument/Section/Chunk），绝不修改原始文件。
完成后台任务链自动衔接 index 任务（embedding+tsvector）。
"""
from __future__ import annotations

import pymupdf
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.adapters.parsers import pymupdf_pipeline
from app.adapters.storage import BlobStore
from app.core.config import get_settings
from app.domain.models import DocumentVersion, Paper, PaperChunk, ParsedDocument, PaperSection

PIPELINE = "pymupdf_fast"


def _parse_with(pipeline: str, path: str) -> dict:
    """按管线名解析（P2 默认 pymupdf_fast；docling 结构层按需/后台执行）。"""
    if pipeline == "docling":
        from app.adapters.parsers import docling_pipeline

        return docling_pipeline.parse_document(path)
    if pipeline in ("pymupdf_fast", "", None):
        return pymupdf_pipeline.parse_document(path)
    raise RuntimeError(f"未知解析管线: {pipeline}")


def _current_file(session: Session, paper_id: int):
    ver = (
        session.query(DocumentVersion)
        .filter(DocumentVersion.paper_id == paper_id, DocumentVersion.is_current.is_(True))
        .first()
    )
    if ver is None or ver.file is None:
        return None
    return ver.file


def run_parse_job(session: Session, job, progress) -> None:
    from app.modules.jobs.service import enqueue

    paper = session.get(Paper, job.entity_id)
    if paper is None:
        raise RuntimeError(f"paper {job.entity_id} 不存在")
    pf = _current_file(session, paper.id)
    if pf is None:
        raise RuntimeError("当前版本没有文件（标识符导入的论文需先上传 PDF）")

    pipeline = (job.payload or {}).get("pipeline") or PIPELINE
    path = BlobStore(get_settings().data_dir).resolve(pf.storage_path)
    progress(10, f"解析（{pipeline}）")
    result = _parse_with(pipeline, str(path))

    progress(55, "写入解析版本")
    # 旧版本让位（同管线旧版让位；切换管线时新版直接接管 active）
    olds = session.scalars(
        select(ParsedDocument).where(
            ParsedDocument.paper_id == paper.id, ParsedDocument.is_active.is_(True)
        )
    ).all()
    for old in olds:
        old.is_active = False

    parsed = ParsedDocument(
        paper_file_id=pf.id,
        paper_id=paper.id,
        pipeline=pipeline,
        parser_version=(pymupdf.__version__ if pipeline == "pymupdf_fast" and hasattr(pymupdf, "__version__") else "docling"),
        status="done",
        quality_grade=result["quality"],
        page_count=result["page_count"],
        text_stats=result["stats"],
        is_active=True,
    )
    session.add(parsed)
    session.flush()

    # 章节落库
    sec_id_map: dict[int, int] = {}
    for i, s in enumerate(result["sections"]):
        row = PaperSection(
            parsed_document_id=parsed.id,
            parent_id=sec_id_map.get(s["parent_index"]),
            level=s["level"], title=s["title"], order_index=i,
            section_kind=s["kind"], page_start=s["page_start"], page_end=s["page_end"],
            char_start=s["char_start"], char_end=s["char_end"], inferred=True,
        )
        session.add(row)
        session.flush()
        sec_id_map[i] = row.id

    # 分块落库（embedding/tsvector 由 index 任务补）
    for c in result["chunks"]:
        session.add(PaperChunk(
            parsed_document_id=parsed.id, paper_id=paper.id,
            chunk_index=c["chunk_index"], breadcrumb=c["breadcrumb"], text=c["text"],
            token_count=c["token_count"], page_start=c["page_start"], page_end=c["page_end"],
            char_start=c["char_start"], char_end=c["char_end"],
        ))

    progress(85, "派发索引任务")
    enqueue(session, job_type="index", entity_type="parsed_document", entity_id=parsed.id,
            priority=5)
    session.commit()
    progress(100, "完成")


def get_active_document(session: Session, paper_id: int) -> ParsedDocument | None:
    return (
        session.query(ParsedDocument)
        .join(DocumentVersion, (DocumentVersion.paper_file_id == ParsedDocument.paper_file_id)
              & (DocumentVersion.paper_id == ParsedDocument.paper_id))
        .filter(ParsedDocument.paper_id == paper_id, ParsedDocument.is_active.is_(True),
                DocumentVersion.is_current.is_(True))
        .order_by(ParsedDocument.id.desc())
        .first()
    )
