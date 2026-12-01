"""阅读与检索 API（P2）：解析 / 章节树 / 问答 / 全库检索 / 证据定位。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.domain.models import PaperChunk, PaperSection, DocumentVersion, PaperFile
from app.modules.documents import service as documents_service
from app.modules.jobs.service import enqueue
from app.modules.parsing import service as parsing_service
from app.modules.retrieval import service as retrieval_service
from app.modules.workspace.service import get_default_workspace

router = APIRouter(tags=["reading"])


@router.post("/papers/{paper_id}/reindex")
def reindex_paper(paper_id: int, db: Session = Depends(get_db)):
    parsed = parsing_service.get_active_document(db, paper_id)
    if parsed is None:
        raise HTTPException(422, "请先解析当前 PDF")
    job = enqueue(db, job_type="index", entity_type="parsed_document", entity_id=parsed.id,
                  payload={"force": True})
    db.commit()
    return {"job_id": job.id}


@router.get("/papers/{paper_id}/files/{paper_file_id}")
def version_file(paper_id: int, paper_file_id: int, db: Session = Depends(get_db)):
    from fastapi.responses import FileResponse
    from app.adapters.storage import BlobStore
    from app.core.config import get_settings

    version = db.scalar(select(DocumentVersion).where(
        DocumentVersion.paper_id == paper_id, DocumentVersion.paper_file_id == paper_file_id))
    if version is None:
        raise HTTPException(404, "文件不属于这篇论文")
    file = db.get(PaperFile, paper_file_id)
    return FileResponse(BlobStore(get_settings().data_dir).resolve(file.storage_path),
                        media_type="application/pdf")


@router.post("/papers/{paper_id}/parse")
def parse_paper(paper_id: int, body: dict | None = None, db: Session = Depends(get_db)):
    """body 可选 {"pipeline": "pymupdf_fast" | "docling"}（默认 pymupdf_fast）。"""
    pipeline = (body or {}).get("pipeline")
    if pipeline not in (None, "pymupdf_fast", "docling"):
        raise HTTPException(422, "pipeline 仅支持 pymupdf_fast | docling")
    try:
        documents_service.get_paper_or_404(db, paper_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    ws = get_default_workspace(db)
    job = enqueue(db, job_type="parse", entity_type="paper", entity_id=paper_id,
                  payload={"pipeline": pipeline or "pymupdf_fast"}, workspace_id=ws.id)
    db.commit()
    return {"job_id": job.id}


@router.get("/papers/{paper_id}/document")
def get_document(paper_id: int, db: Session = Depends(get_db)):
    parsed = parsing_service.get_active_document(db, paper_id)
    if parsed is None:
        return {"parsed": False}
    sections = (
        db.query(PaperSection)
        .filter(PaperSection.parsed_document_id == parsed.id)
        .order_by(PaperSection.order_index)
        .all()
    )
    chunk_count = (
        db.query(PaperChunk).filter(PaperChunk.parsed_document_id == parsed.id).count()
    )
    return {
        "parsed": True,
        "parsed_document_id": parsed.id,
        "pipeline": parsed.pipeline,
        "quality": parsed.quality_grade,
        "page_count": parsed.page_count,
        "chunk_count": chunk_count,
        "stats": parsed.text_stats,
        "sections": [
            {"id": s.id, "level": s.level, "title": s.title, "kind": s.section_kind,
             "page_start": s.page_start, "page_end": s.page_end, "inferred": s.inferred}
            for s in sections
        ],
    }


class AskIn(BaseModel):
    question: str


@router.post("/papers/{paper_id}/ask")
def ask_paper(paper_id: int, body: AskIn, db: Session = Depends(get_db)):
    if not body.question.strip():
        raise HTTPException(422, "问题不能为空")
    try:
        return retrieval_service.ask(db, paper_id, body.question.strip())
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc  # 模型端点不可用等


@router.post("/papers/{paper_id}/ask/stream")
def ask_paper_stream(paper_id: int, body: AskIn, db: Session = Depends(get_db)):
    """SSE 流式问答：event evidence（先推证据）→ data token* → event done。"""
    from fastapi.responses import StreamingResponse

    if not body.question.strip():
        raise HTTPException(422, "问题不能为空")
    question = body.question.strip()
    gen = retrieval_service.ask_stream(db, paper_id, question)
    return StreamingResponse(
        gen, media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    paper_id: int | None = None
    topic_id: int | None = None
    top_k: int = Field(default=8, ge=1, le=40)


@router.post("/search")
def search(body: SearchIn, db: Session = Depends(get_db)):
    """全库/主题/单篇混合检索。topic_id 时展开为论文集合在 SQL 层过滤。"""
    paper_ids: list[int] | None = None
    if body.paper_id is None and body.topic_id is not None:
        from app.domain.models import PaperTopic

        paper_ids = list(db.scalars(
            select(PaperTopic.paper_id).where(PaperTopic.topic_id == body.topic_id)
        ))
        if not paper_ids:
            return {"results": []}

    try:
        hits = retrieval_service.hybrid_search(
            db, body.query, paper_id=body.paper_id, paper_ids=paper_ids, top_k=body.top_k,
        )
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"results": hits}


@router.get("/papers/{paper_id}/chunks/{chunk_id}/locate")
def locate_chunk(paper_id: int, chunk_id: int, db: Session = Depends(get_db)):
    chunk = db.get(PaperChunk, chunk_id)
    if chunk is None or chunk.paper_id != paper_id:
        raise HTTPException(404, "证据块不属于这篇论文")
    try:
        return retrieval_service.locate_quote(db, chunk_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
