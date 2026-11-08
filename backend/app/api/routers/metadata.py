"""元数据 API：人工修正 / 刷新 / 影子建议裁决（挂在 /papers/{id}/metadata 下）。

属于 metadata 模块的 HTTP 出口（模块自身不建 router，HTTP 编排归 API 层）。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.routers.documents import _serialize
from app.core.db import get_db
from app.domain.models import utcnow
from app.modules.documents import service as documents_service
from app.modules.documents import schemas as S
from app.modules.jobs.service import enqueue
from app.modules.metadata import service as metadata_service
from app.modules.workspace.service import get_default_workspace

router = APIRouter(prefix="/papers", tags=["metadata"])


@router.patch("/{paper_id}/metadata")
def patch_metadata(paper_id: int, body: S.MetadataUpdate, db: Session = Depends(get_db)):
    """人工修正：写入字段值 + 标记 manual + 锁定（外部永不覆盖）。"""
    try:
        p = documents_service.get_paper_or_404(db, paper_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    meta = metadata_service.ensure_metadata_row(db, paper_id)
    data = body.model_dump(exclude_none=True)
    if not data:
        raise HTTPException(422, "没有要更新的字段")
    prov = meta.field_provenance or {}
    now = utcnow().isoformat()
    for field, value in data.items():
        setattr(meta, field, value)
        prov[field] = {"source": "manual", "confidence": None, "fetched_at": now}
        if field not in meta.locked_fields:
            meta.locked_fields = list(meta.locked_fields or []) + [field]
        if field in (meta.suggested_fields or {}):
            sugg = dict(meta.suggested_fields or {})
            sugg.pop(field, None)
            meta.suggested_fields = sugg
        if field == "title":
            p.display_title = value
    meta.field_provenance = prov
    db.commit()
    return _serialize(db, p, detail=True)


@router.post("/{paper_id}/metadata/refresh")
def refresh_metadata(paper_id: int, db: Session = Depends(get_db)):
    try:
        documents_service.get_paper_or_404(db, paper_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    ws = get_default_workspace(db)
    job = enqueue(db, job_type="metadata", entity_type="paper", entity_id=paper_id,
                  workspace_id=ws.id)
    db.commit()
    return {"job_id": job.id}


@router.post("/{paper_id}/metadata/suggested/{field}")
def act_on_suggestion(paper_id: int, field: str, body: S.SuggestedAction,
                      db: Session = Depends(get_db)):
    if body.action not in ("accept", "reject"):
        raise HTTPException(422, "action 仅支持 accept | reject")
    try:
        result = metadata_service.refresh_suggestions(db, paper_id, field, body.action)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return result
