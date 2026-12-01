import re

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.citations import service
from app.modules.parsing.service import get_active_document
from app.modules.retrieval import service as retrieval

router = APIRouter(tags=['citations'])


@router.get('/papers/{paper_id}/reader-file')
def reader_file(paper_id: int, file_id: int | None = Query(default=None, gt=0), db: Session = Depends(get_db)):
    try:
        file, _ = service.source_file(db, paper_id, file_id)
        return {'paper_file_id': file.id, 'page_count': file.page_count}
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


class CitationIn(BaseModel):
    file_id: int = Field(gt=0)
    marker_id: str = Field(min_length=1, max_length=80)
    number: int = Field(ge=0, le=9999)


class RelatedIn(CitationIn):
    target_paper_id: int = Field(gt=0)
    target_file_id: int = Field(gt=0)


class FindIn(BaseModel):
    file_id: int = Field(gt=0)
    query: str = Field(min_length=2, max_length=120)


@router.post('/papers/{paper_id}/find-text')
def find_text(paper_id: int, body: FindIn, db: Session = Depends(get_db)):
    import pymupdf
    from app.adapters.citations import normalized_rect
    if len(body.query.strip()) < 2:
        raise HTTPException(422, '请输入至少两个有效字符')
    try:
        file, path = service.source_file(db, paper_id, body.file_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from None
    locations = []
    with pymupdf.open(str(path)) as doc:
        for page in doc:
            rects = page.search_for(body.query.strip())
            if rects:
                locations.append({'page': page.number + 1, 'rects': [normalized_rect(page, r) for r in rects[:20]]})
            if len(locations) >= 30:
                break
    return {'paper_file_id': file.id, 'locations': locations}


@router.get('/papers/{paper_id}/citations')
def citation_page(paper_id: int, page: int = Query(default=1, ge=1),
                  file_id: int | None = Query(default=None, gt=0), db: Session = Depends(get_db)):
    try:
        return service.citation_page(db, paper_id, page, file_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post('/papers/{paper_id}/citations/resolve')
def resolve(paper_id: int, body: CitationIn, db: Session = Depends(get_db)):
    try:
        return service.resolve(db, paper_id, body.file_id, body.marker_id, body.number)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post('/papers/{paper_id}/citations/related')
def related(paper_id: int, body: RelatedIn, db: Session = Depends(get_db)):
    result = resolve(paper_id, body, db)
    selected = next((m for m in result['matches'] if m['paper_id'] == body.target_paper_id), None)
    if selected is None:
        raise HTTPException(422, '请选择当前引用匹配结果中的论文')
    parsed = get_active_document(db, body.target_paper_id)
    if parsed is None:
        return {'status': 'not_parsed', 'message': '目标论文尚未解析，可先阅读 PDF，解析后重试定位。', 'candidates': []}
    if parsed.paper_file_id != body.target_file_id:
        return {'status': 'version_changed', 'message': '目标论文版本已变化，请重新匹配文献后检索。', 'candidates': []}
    context = re.sub(r'\[[\d\s,，;；–—-]+\]', '', result['marker']['context']).strip()
    if len(context) < 20:
        return {'status': 'not_found', 'message': '引用上下文过短，尚不能可靠定位相关段落。', 'candidates': []}
    try:
        hits = retrieval.hybrid_search(db, context[:1800], paper_id=body.target_paper_id,
                                       parsed_document_id=parsed.id, top_k=5)
    except Exception:  # Model failure must not block PDF reading or expose credentials/provider details.
        return {'status': 'unavailable', 'message': '相关段落检索暂不可用，请检查本地 embedding 服务或重建索引；仍可阅读 PDF。', 'candidates': []}
    from app.core.config import get_settings
    reliable = [h for h in hits if h.get('dist') is not None and h['dist'] <= get_settings().ask_relevance_max_dist]
    return {'status': 'candidates' if reliable else 'not_found',
            'message': '以下是基于引用上下文检索的候选段落，不表示原文已支持该结论。' if reliable else
                       '未定位到足够相关的段落；可以手动阅读目标论文。',
            'parsed_document_id': parsed.id, 'candidates': reliable}
