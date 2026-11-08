"""任务服务：入队 / 查询 / 重试（DB 队列，无消息中间件）。"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain.models import ProcessingJob, utcnow


def enqueue(
    session: Session,
    *,
    job_type: str,
    entity_type: str,
    entity_id: int,
    payload: dict | None = None,
    priority: int = 0,
    depends_on_id: int | None = None,
    workspace_id: int | None = None,
) -> ProcessingJob:
    job = ProcessingJob(
        job_type=job_type,
        entity_type=entity_type,
        entity_id=entity_id,
        payload=payload or {},
        priority=priority,
        depends_on_id=depends_on_id,
        workspace_id=workspace_id,
    )
    session.add(job)
    session.flush()
    return job


def claim_next(session: Session) -> ProcessingJob | None:
    """领取一个可执行任务（FOR UPDATE SKIP LOCKED，多 worker 安全）。

    depends_on_id 非空时要求前置任务已 succeeded。
    """
    row = session.execute(
        select(ProcessingJob)
        .filter(
            ProcessingJob.status == "queued",
            (
                ProcessingJob.depends_on_id.is_(None)
                | ProcessingJob.depends_on_id.in_(
                    select(ProcessingJob.id).filter(ProcessingJob.status == "succeeded")
                )
            ),
        )
        .order_by(ProcessingJob.priority.desc(), ProcessingJob.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).scalar_one_or_none()
    if row is None:
        return None
    row.status = "running"
    row.worker_pid = __import__("os").getpid()
    row.started_at = utcnow()
    row.attempt += 1
    session.commit()
    return row


def mark_progress(job: ProcessingJob, pct: float, stage: str | None = None) -> None:
    job.progress = max(0.0, min(100.0, pct))
    if stage is not None:
        job.stage = stage


def finish(session: Session, job: ProcessingJob, *, ok: bool, error: dict | None = None) -> None:
    job.status = "succeeded" if ok else "failed"
    job.progress = 100.0 if ok else job.progress
    job.error = error
    job.finished_at = utcnow()
    session.commit()


def retry(session: Session, job_id: int) -> ProcessingJob:
    job = session.get(ProcessingJob, job_id)
    if job is None:
        raise LookupError("任务不存在")
    if job.status not in ("failed", "cancelled"):
        raise ValueError("只有失败/取消的任务可以重试")
    job.status = "queued"
    job.error = None
    job.progress = 0.0
    job.stage = None
    session.commit()
    return job


def cleanup_history(session: Session) -> int:
    """清理过期任务历史（默认保留 90 天）。"""
    from datetime import timedelta

    keep_days = get_settings().job_history_keep_days
    cutoff = utcnow() - timedelta(days=keep_days)
    result = session.execute(
        ProcessingJob.__table__.delete().where(
            ProcessingJob.status.in_(["succeeded", "failed", "cancelled"]),
            ProcessingJob.finished_at < cutoff,
        )
    )
    session.commit()
    return result.rowcount or 0
