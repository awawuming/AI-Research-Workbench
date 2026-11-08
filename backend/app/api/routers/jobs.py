"""任务 API：查询 / 重试 / SSE 进度流。"""
from __future__ import annotations

import json
import time

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import SessionLocal, get_db
from app.domain.models import ProcessingJob
from app.modules.jobs.service import retry

router = APIRouter(prefix="/jobs", tags=["jobs"])

_TERMINAL = {"succeeded", "failed", "cancelled"}


def _job_out(j: ProcessingJob) -> dict:
    return {
        "id": j.id, "job_type": j.job_type, "entity_type": j.entity_type,
        "entity_id": j.entity_id, "status": j.status, "progress": j.progress,
        "stage": j.stage, "error": j.error, "attempt": j.attempt,
        "depends_on_id": j.depends_on_id,
        "created_at": j.created_at, "started_at": j.started_at, "finished_at": j.finished_at,
    }


@router.get("")
def list_jobs(status: str | None = None, entity_id: int | None = None,
              limit: int = 50, db: Session = Depends(get_db)):
    stmt = select(ProcessingJob).order_by(ProcessingJob.id.desc()).limit(min(limit, 200))
    if status:
        stmt = stmt.where(ProcessingJob.status == status)
    if entity_id:
        stmt = stmt.where(ProcessingJob.entity_id == entity_id)
    rows = db.scalars(stmt).all()
    return [_job_out(j) for j in rows]


@router.get("/{job_id}")
def get_job(job_id: int, db: Session = Depends(get_db)):
    j = db.get(ProcessingJob, job_id)
    if j is None:
        raise HTTPException(404, "任务不存在")
    return _job_out(j)


@router.post("/{job_id}/retry")
def retry_job(job_id: int, db: Session = Depends(get_db)):
    try:
        j = retry(db, job_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _job_out(j)


@router.get("/{job_id}/events")
def job_events(job_id: int):
    """SSE 进度流：轮询 DB 推送，直到任务进入终态。单用户场景足够。"""
    interval = get_settings().worker_poll_interval

    def gen():
        last: str | None = None
        for _ in range(600):  # 上限 ~5 分钟防悬挂
            with SessionLocal() as session:
                j = session.get(ProcessingJob, job_id)
                if j is None:
                    yield f"event: error\ndata: {json.dumps({'message': 'job not found'})}\n\n"
                    return
                payload = json.dumps(_job_out(j), default=str, ensure_ascii=False)
                if payload != last:
                    last = payload
                    yield f"data: {payload}\n\n"
                if j.status in _TERMINAL:
                    yield "event: done\ndata: {}\n\n"
                    return
            time.sleep(interval)

    return StreamingResponse(
        gen(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
