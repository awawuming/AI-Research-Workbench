"""导出 API（F7 最小实现）：论文元数据 CSV / JSON。"""
from __future__ import annotations

import csv
import io
import json

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.db import get_db
from app.domain.models import Paper, PaperTag, Tag

router = APIRouter(prefix="/export", tags=["export"])


def _collect(session: Session, include_deleted: bool = False):
    stmt = select(Paper).options(selectinload(Paper.topics))
    if not include_deleted:
        stmt = stmt.where(Paper.deleted_at.is_(None))
    papers = session.scalars(stmt.order_by(Paper.id)).all()
    tag_map: dict[int, list[str]] = {}
    for paper_id, name in session.execute(
        select(PaperTag.paper_id, Tag.name).join(Tag, Tag.id == PaperTag.tag_id)
    ):
        tag_map.setdefault(paper_id, []).append(name)
    return papers, tag_map


@router.get("/papers.csv")
def export_csv(session: Session = Depends(get_db)):
    papers, tag_map = _collect(session)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "title", "authors", "year", "venue", "venue_type", "doi",
                     "arxiv_id", "citation_count", "language", "status", "starred",
                     "topics", "tags", "created_at"])
    for p in papers:
        meta = p.metadata_row
        authors = "; ".join(a.get("name", "") for a in (meta.authors or [])) if meta else ""
        writer.writerow([
            p.id,
            (meta.title if meta and meta.title else p.display_title),
            authors,
            meta.year if meta else None,
            meta.venue if meta else None,
            meta.venue_type if meta else None,
            p.doi, p.arxiv_id,
            meta.citation_count if meta else None,
            p.language, p.status, p.starred,
            "; ".join(t.name for t in p.topics),
            "; ".join(tag_map.get(p.id, [])),
            p.created_at.isoformat(),
        ])
    # utf-8-sig：Excel 打开中文不乱码
    return Response(
        content="\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=papers.csv"},
    )


@router.get("/papers.json")
def export_json(session: Session = Depends(get_db)):
    papers, tag_map = _collect(session)
    out = []
    for p in papers:
        meta = p.metadata_row
        out.append({
            "id": p.id,
            "display_title": p.display_title,
            "metadata": {
                "title": meta.title if meta else None,
                "authors": meta.authors if meta else None,
                "year": meta.year if meta else None,
                "venue": meta.venue if meta else None,
                "abstract": meta.abstract if meta else None,
                "keywords": meta.keywords if meta else None,
                "citation_count": meta.citation_count if meta else None,
                "field_provenance": meta.field_provenance if meta else None,
            } if meta else None,
            "doi": p.doi, "arxiv_id": p.arxiv_id, "language": p.language,
            "status": p.status, "starred": p.starred,
            "topics": [t.name for t in p.topics],
            "tags": tag_map.get(p.id, []),
            "created_at": p.created_at.isoformat(),
        })
    return Response(
        content=json.dumps(out, ensure_ascii=False, indent=2, default=str),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=papers.json"},
    )
