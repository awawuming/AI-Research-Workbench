import json
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.adapters import analysis_config, model_adapter
from app.core.db import get_db, SessionLocal
from app.domain.models import AnalysisRun, ResearchAnnotation, utcnow
from app.modules.research import service
from app.modules.retrieval.validation import check_citations

router = APIRouter(tags=['analysis'])


class AnalysisSettings(BaseModel):
    model_config = ConfigDict(extra='forbid')
    enabled: bool = False
    provider: Literal['deepseek', 'opencode', 'opencode-go', 'custom'] = 'deepseek'
    base_url: str = Field(max_length=500)
    model: str = Field(max_length=200)
    protocol: Literal['chat', 'responses'] = 'chat'
    timeout: int = Field(default=90, ge=10, le=180)
    stream: bool = True
    use_proxy: bool = False
    api_key: SecretStr | None = None
    clear_key: bool = False


class Selection(BaseModel):
    paper_id: int = Field(gt=0)
    file_id: int = Field(gt=0)
    page: int = Field(gt=0)
    text: str = Field(min_length=2, max_length=8000)


class AnalysisIn(BaseModel):
    mode: Literal['explain', 'review', 'compare', 'question']
    paper_ids: list[Annotated[int, Field(gt=0)]] = Field(min_length=1, max_length=6)
    question: str = Field(default='', max_length=4000)
    selection: Selection | None = None
    force: bool = False
    document_files: dict[Annotated[int, Field(gt=0)], Annotated[int, Field(gt=0)]] = Field(default_factory=dict)


class NoteIn(BaseModel):
    selection: Selection | None = None
    chunk_id: int | None = Field(default=None, gt=0)
    note: str = Field(default='', max_length=20000)


class NoteUpdate(BaseModel):
    note: str = Field(max_length=20000)
    revision: int = Field(ge=1)


def safe_model_error(exc):
    status = getattr(exc, 'status_code', None)
    if status in (401, 403):
        return '分析接口认证或权限失败，请检查 Key、套餐与模型权限'
    if status == 429:
        return '分析接口限流或额度不足，请稍后重试或检查服务商额度'
    if status == 404:
        return '分析接口或模型不存在，请检查根地址、协议与模型名称'
    if 'timeout' in type(exc).__name__.lower():
        return '分析接口超时，请重试或调整超时设置'
    return '分析服务暂不可用，请检查配置、网络或更换服务后重试'


@router.get('/analysis/settings')
def get_settings():
    return analysis_config.public()


@router.put('/analysis/settings')
def put_settings(body: AnalysisSettings):
    try:
        return analysis_config.save(body.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post('/analysis/check')
def check_settings():
    try:
        profile = analysis_config.profile()
        chunks = model_adapter.stream_profile(profile, [{'role': 'user', 'content': 'Reply only OK.'}], session_id='arw-connection-check')
        try:
            first = next(chunks, '')
        finally:
            chunks.close()
        return {'ok': bool(first), 'message': '连接成功' if first else '接口未返回文本，请检查模型及协议'}
    except Exception as exc:
        return {'ok': False, 'message': safe_model_error(exc)}


@router.post('/analysis/preview')
def preview(body: AnalysisIn, db: Session = Depends(get_db)):
    try:
        sources = service.collect_sources(db, body.paper_ids, body.selection.model_dump() if body.selection else None,
            mode=body.mode, document_files=body.document_files)
        return {'sources': sources, 'characters': sum(len(s['quote']) for s in sources)}
    except (ValueError, LookupError) as exc:
        raise HTTPException(422, str(exc)) from None


def event(name, value):
    return f'event: {name}\ndata: {json.dumps(value, ensure_ascii=False)}\n\n'


def finished_event(run_id):
    with SessionLocal() as db:
        return event('done', service.serialize_run(db.get(AnalysisRun, run_id)))


def run_events(run_id, profile):
    answer = ''
    try:
        with SessionLocal() as db:
            run = db.get(AnalysisRun, run_id)
            messages = service.messages_for(run)
            sources = run.sources
            yield event('start', {**service.serialize_run(run), 'cached': False})
        session_id = 'arw-' + uuid5(NAMESPACE_URL, '|'.join(str(s['paper_file_id']) for s in sources)).hex
        for token in model_adapter.stream_profile(profile, messages, session_id=session_id):
            with SessionLocal() as db:
                state = db.scalar(select(AnalysisRun.status).where(AnalysisRun.id == run_id))
            if state != 'running':
                yield finished_event(run_id)
                return
            answer += token
            if len(answer) > 50000:
                raise RuntimeError('response too long')
            yield event('token', {'token': token})
        checked = check_citations(answer, sources)
        status = 'complete' if checked['citation_status'] == 'valid' else 'not_found' if checked['citation_status'] == 'not_found' else 'invalid'
        with SessionLocal() as db:
            count = db.execute(update(AnalysisRun).where(AnalysisRun.id == run_id, AnalysisRun.status == 'running')
                .values(answer=checked['answer'], status=status, finished_at=utcnow())).rowcount
            db.commit()
            if not count:
                yield finished_event(run_id)
                return
        yield finished_event(run_id)
    except GeneratorExit:
        with SessionLocal() as db:
            db.execute(update(AnalysisRun).where(AnalysisRun.id == run_id, AnalysisRun.status == 'running')
                .values(status='cancelled', finished_at=utcnow()))
            db.commit()
        raise
    except Exception as exc:
        message = safe_model_error(exc)
        with SessionLocal() as db:
            db.execute(update(AnalysisRun).where(AnalysisRun.id == run_id, AnalysisRun.status == 'running')
                .values(status='failed', error=message, finished_at=utcnow()))
            db.commit()
        yield event('error', {'message': message})


@router.post('/analysis/run')
def analyze(body: AnalysisIn, db: Session = Depends(get_db)):
    try:
        config = analysis_config.read()
        profile = analysis_config.profile(config)
        run, cached = service.prepare_analysis(db, body.model_dump(), config)
    except (ValueError, LookupError, RuntimeError) as exc:
        raise HTTPException(422, str(exc)) from None
    if cached:
        result = service.serialize_run(run)
        return StreamingResponse(iter([event('start', {**result, 'cached': True}), event('done', result)]), media_type='text/event-stream')
    return StreamingResponse(run_events(run.id, profile), media_type='text/event-stream',
                             headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


@router.get('/papers/{paper_id}/analysis-runs')
def history(paper_id: int, db: Session = Depends(get_db)):
    service.paper_or_error(db, paper_id)
    runs = db.scalars(select(AnalysisRun).where(AnalysisRun.primary_paper_id == paper_id)
                      .order_by(AnalysisRun.id.desc()).limit(50)).all()
    return [service.serialize_run(run) for run in runs]


@router.post('/analysis/runs/{run_id}/cancel')
def cancel(run_id: int, db: Session = Depends(get_db)):
    db.execute(update(AnalysisRun).where(AnalysisRun.id == run_id, AnalysisRun.status == 'running')
               .values(status='cancelled', finished_at=utcnow()))
    db.commit()
    return {'ok': True}


@router.get('/analysis/runs/{run_id}.md')
def export_analysis(run_id: int, db: Session = Depends(get_db)):
    run = db.get(AnalysisRun, run_id)
    if run is None:
        raise HTTPException(404, '分析记录不存在')
    text = f'# 论文分析记录\n\n状态：{run.status}\n模型：{run.provider} / {run.model}\n\n{run.answer}\n\n## 来源片段\n\n'
    for source in run.sources:
        text += f"[{source['index']}] {source['paper_title']} · 文件版本 {source['paper_file_id']} · 第 {source['page']} 页\n\n> " + source['quote'].replace('\n', '\n> ') + '\n\n'
    return Response(text, media_type='text/markdown', headers={'Content-Disposition': f'attachment; filename=analysis-{run_id}.md'})


@router.get('/papers/{paper_id}/annotations')
def notes(paper_id: int, db: Session = Depends(get_db)):
    service.paper_or_error(db, paper_id)
    rows = db.scalars(select(ResearchAnnotation).where(ResearchAnnotation.owner_paper_id == paper_id,
        ResearchAnnotation.deleted_at.is_(None)).order_by(ResearchAnnotation.id.desc())).all()
    return [service.annotation_dict(row) for row in rows]


@router.post('/papers/{paper_id}/annotations')
def add_note(paper_id: int, body: NoteIn, db: Session = Depends(get_db)):
    if bool(body.selection) == bool(body.chunk_id):
        raise HTTPException(422, '必须且只能提供选区或证据块之一')
    try:
        return service.add_annotation(db, paper_id, body.model_dump())
    except (ValueError, LookupError) as exc:
        raise HTTPException(422, str(exc)) from None


@router.get('/papers/{paper_id}/annotations.md')
def export_notes(paper_id: int, db: Session = Depends(get_db)):
    rows = notes(paper_id, db)
    text = '# 论文证据与批注\n\n'
    for row in rows:
        from app.domain.models import Paper
        paper = db.get(Paper, row['source_paper_id'])
        text += f"## {paper.display_title if paper else '来源论文'} · 第 {row['page']} 页\n\n文件版本：{row['paper_file_id']}\n\n> "
        text += row['quote'].replace('\n', '\n> ') + '\n\n我的笔记：\n\n' + row['note'] + '\n\n'
    return Response(text, media_type='text/markdown', headers={'Content-Disposition': f'attachment; filename=notes-{paper_id}.md'})


@router.put('/annotations/{note_id}')
def edit_note(note_id: int, body: NoteUpdate, db: Session = Depends(get_db)):
    count = db.execute(update(ResearchAnnotation).where(ResearchAnnotation.id == note_id,
        ResearchAnnotation.revision == body.revision, ResearchAnnotation.deleted_at.is_(None))
        .values(note=body.note, revision=body.revision + 1, updated_at=utcnow())).rowcount
    if not count:
        db.rollback(); raise HTTPException(409, '批注已被修改或删除，请刷新后重试；当前输入不会自动覆盖')
    db.commit()
    return service.annotation_dict(db.get(ResearchAnnotation, note_id))


@router.delete('/annotations/{note_id}')
def delete_note(note_id: int, db: Session = Depends(get_db)):
    db.execute(update(ResearchAnnotation).where(ResearchAnnotation.id == note_id).values(deleted_at=utcnow()))
    db.commit()
    return {'ok': True}
