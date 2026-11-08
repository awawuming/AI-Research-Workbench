"""文献 API（/api/v1/papers）。路由层是编排点：导入成功后派发 metadata 任务。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.db import get_db
from app.domain.models import DocumentVersion, Paper, PaperMetadata
from app.modules.documents import service as documents_service
from app.modules.documents import schemas as S
from app.modules.jobs.service import enqueue
from app.modules.workspace.service import get_default_workspace

router = APIRouter(prefix="/papers", tags=["papers"])


def _serialize(session: Session, p, *, detail: bool = False) -> dict:
    from app.domain.models import PaperTag, Tag

    meta = p.metadata_row
    tag_rows = (
        session.query(Tag).join(PaperTag, PaperTag.tag_id == Tag.id)
        .filter(PaperTag.paper_id == p.id).all()
    )
    current = next((v for v in p.versions if v.is_current), None)
    base = {
        "id": p.id,
        "display_title": p.display_title,
        "status": p.status,
        "starred": p.starred,
        "doi": p.doi,
        "arxiv_id": p.arxiv_id,
        "language": p.language,
        "deleted_at": p.deleted_at,
        "created_at": p.created_at,
        "updated_at": p.updated_at,
        "topics": [{"id": t.id, "name": t.name, "color": t.color} for t in p.topics],
        "tags": [{"id": t.id, "name": t.name} for t in tag_rows],
        "has_file": current is not None and current.file is not None,
        "year": getattr(meta, "year", None) if meta else None,
        "venue": getattr(meta, "venue", None) if meta else None,
    }
    if detail:
        base["versions"] = [
            {
                "id": v.id, "version_no": v.version_no, "label": v.label,
                "is_current": v.is_current, "origin": v.origin,
                "paper_file_id": v.paper_file_id,
                "original_filename": v.file.original_filename if v.file else None,
                "sha256": v.file.sha256 if v.file else None,
                "size_bytes": v.file.size_bytes if v.file else None,
                "page_count": v.file.page_count if v.file else None,
                "has_text_layer": v.file.has_text_layer if v.file else None,
            }
            for v in sorted(p.versions, key=lambda x: x.version_no)
        ]
        if meta is not None:
            base["metadata_row"] = {
                "title": meta.title,
                "authors": meta.authors or [],
                "year": meta.year,
                "venue": meta.venue,
                "venue_type": meta.venue_type,
                "volume": meta.volume,
                "issue": meta.issue,
                "pages": meta.pages,
                "abstract": meta.abstract,
                "keywords": meta.keywords or [],
                "citation_count": meta.citation_count,
                "language": meta.language,
                "field_provenance": meta.field_provenance or {},
                "locked_fields": meta.locked_fields or [],
                "suggested_fields": meta.suggested_fields or {},
                "citation_history": meta.citation_history or [],
            }
        else:
            base["metadata_row"] = None
    return base


@router.post("/import-files", response_model=S.ImportReport)
def import_files(
    files: list[UploadFile] = File(...),
    on_duplicate: str = Form("skip"),  # skip | new_version
    paper_id: int | None = Form(None),  # 上传新版本时指定目标论文
    db: Session = Depends(get_db),
):
    if on_duplicate not in ("skip", "new_version"):
        raise HTTPException(422, "on_duplicate 仅支持 skip | new_version")
    ws = get_default_workspace(db)
    items: list[S.ImportItemReport] = []
    for f in files:
        content = f.file.read()
        item = documents_service.import_file(
            db, ws.id, f.filename or "untitled.pdf", content,
            on_duplicate=on_duplicate, target_paper_id=paper_id,
        )
        if item.kind in ("imported", "new_version"):
            enqueue(db, job_type="metadata", entity_type="paper", entity_id=item.paper_id,
                    workspace_id=ws.id)
            enqueue(db, job_type="parse", entity_type="paper", entity_id=item.paper_id,
                    workspace_id=ws.id)
        items.append(S.ImportItemReport(**item.__dict__))
    db.commit()
    return S.ImportReport(
        items=items,
        imported=sum(1 for i in items if i.kind in ("imported", "new_version")),
        duplicates=sum(1 for i in items if i.kind == "duplicate_file"),
        failed=sum(1 for i in items if i.kind == "failed"),
    )


@router.post("/import-identifier", response_model=S.ImportItemReport)
def import_identifier(body: dict, db: Session = Depends(get_db)):
    raw = (body or {}).get("identifier", "").strip()
    if not raw:
        raise HTTPException(422, "identifier 不能为空")
    ws = get_default_workspace(db)
    item = documents_service.import_identifier(db, ws.id, raw)
    if item.kind == "imported":
        enqueue(db, job_type="metadata", entity_type="paper", entity_id=item.paper_id,
                workspace_id=ws.id)
    db.commit()
    return S.ImportItemReport(**item.__dict__)


@router.get("")
def list_papers(
    q: str | None = None,
    topic_id: int | None = None,
    tag_id: int | None = None,
    status: str | None = None,
    starred: bool | None = None,
    include_deleted: bool = False,
    page: int = 1,
    page_size: int = 50,
    db: Session = Depends(get_db),
):
    from app.domain.models import PaperTag, PaperTopic

    stmt = select(Paper).options(selectinload(Paper.topics))
    if not include_deleted:
        stmt = stmt.where(Paper.deleted_at.is_(None))
    if q:
        like = f"%{q}%"
        stmt = stmt.outerjoin(PaperMetadata, PaperMetadata.paper_id == Paper.id).where(
            or_(Paper.display_title.ilike(like), PaperMetadata.title.ilike(like),
                Paper.doi.ilike(like), Paper.arxiv_id.ilike(like))
        )
    if topic_id:
        stmt = stmt.join(PaperTopic, PaperTopic.paper_id == Paper.id).where(
            PaperTopic.topic_id == topic_id
        )
    if tag_id:
        stmt = stmt.join(PaperTag, PaperTag.paper_id == Paper.id).where(PaperTag.tag_id == tag_id)
    if status:
        stmt = stmt.where(Paper.status == status)
    if starred is not None:
        stmt = stmt.where(Paper.starred == starred)

    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (
        db.execute(
            stmt.order_by(Paper.updated_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
        .scalars()
        .all()
    )
    return {"total": total, "items": [_serialize(db, p) for p in rows]}


@router.get("/{paper_id}")
def get_paper(paper_id: int, db: Session = Depends(get_db)):
    try:
        p = documents_service.get_paper_or_404(db, paper_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return _serialize(db, p, detail=True)


@router.patch("/{paper_id}")
def patch_paper(paper_id: int, body: S.PaperUpdate, db: Session = Depends(get_db)):
    try:
        p = documents_service.update_paper(db, paper_id, **body.model_dump())
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return _serialize(db, p)


@router.delete("/{paper_id}")
def delete_paper(paper_id: int, db: Session = Depends(get_db)):
    if not documents_service.soft_delete(db, paper_id):
        raise HTTPException(404, "论文不存在或已删除")
    return {"ok": True}


@router.post("/{paper_id}/restore")
def restore_paper(paper_id: int, db: Session = Depends(get_db)):
    if not documents_service.restore(db, paper_id):
        raise HTTPException(404, "论文不存在或未处于删除状态")
    return {"ok": True}


@router.get("/{paper_id}/file")
def download_paper_file(paper_id: int, db: Session = Depends(get_db)):
    path = documents_service.open_blob_path(db, paper_id)
    if path is None:
        raise HTTPException(404, "当前版本没有文件")
    ver = (
        db.query(DocumentVersion)
        .filter(DocumentVersion.paper_id == paper_id, DocumentVersion.is_current.is_(True))
        .first()
    )
    filename = ver.file.original_filename if ver and ver.file else "paper.pdf"
    return FileResponse(path, media_type="application/pdf", filename=filename)


@router.post("/{paper_id}/versions", response_model=S.ImportItemReport)
def upload_new_version(
    paper_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    content = file.file.read()
    item = documents_service.new_version_from_file(db, paper_id, file.filename or "v.pdf", content)
    if item.kind == "new_version":
        ws = get_default_workspace(db)
        enqueue(db, job_type="metadata", entity_type="paper", entity_id=paper_id,
                workspace_id=ws.id)
    db.commit()
    return S.ImportItemReport(**item.__dict__)


