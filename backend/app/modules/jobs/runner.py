"""任务执行器：进程内单 worker 线程 + DB 轮询。

单用户本地应用，吞吐要求极低；P2 的重解析任务会走进程池，此处保持简单。
"""
from __future__ import annotations

import threading
import traceback
from collections.abc import Callable

from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.core.config import get_settings
from app.domain.models import ProcessingJob

ProgressCB = Callable[[float, str], None]
Handler = Callable[[Session, ProcessingJob, ProgressCB], None]

_HANDLERS: dict[str, Handler] = {}


def register_handler(job_type: str, fn: Handler) -> None:
    _HANDLERS[job_type] = fn


def _default_handlers() -> None:
    from app.modules.metadata import service as metadata_service
    from app.modules.parsing import service as parsing_service
    from app.modules.retrieval import service as retrieval_service

    register_handler("metadata", metadata_service.run_metadata_job)
    register_handler("parse", parsing_service.run_parse_job)
    register_handler("index", retrieval_service.run_index_job)


def run_one(session: Session) -> int:
    """尝试执行一个任务，返回执行数量（0/1）。"""
    from app.modules.jobs import service as job_service

    job = job_service.claim_next(session)
    if job is None:
        return 0
    handler = _HANDLERS.get(job.job_type)
    try:
        if handler is None:
            raise RuntimeError(f"没有注册的任务处理器: {job.job_type}")
        handler(session, job, lambda pct, stage="": job_service.mark_progress(job, pct, stage))
        session.commit()
        job_service.finish(session, job, ok=True)
    except Exception as exc:  # noqa: BLE001 - 失败必须落库（"失败透明"原则）
        session.rollback()
        job_service.finish(
            session, job, ok=False,
            error={"type": type(exc).__name__, "message": str(exc)[:2000],
                   "traceback": traceback.format_exc()[-2000:]},
        )
    return 1


class JobWorker(threading.Thread):
    """后台 worker 线程。daemon=True，随进程退出。"""

    def __init__(self):
        super().__init__(name="arw-job-worker", daemon=True)
        self._stop = threading.Event()

    def run(self) -> None:
        settings = get_settings()
        _default_handlers()
        while not self._stop.is_set():
            try:
                with SessionLocal() as session:
                    ran = run_one(session)
            except Exception:  # noqa: BLE001 - worker 不允许死亡
                ran = 0
            if ran == 0:
                self._stop.wait(settings.worker_poll_interval)

    def stop(self) -> None:
        self._stop.set()


_worker: JobWorker | None = None


def start_worker() -> JobWorker | None:
    global _worker
    if not get_settings().worker_enabled:
        return None
    _worker = JobWorker()
    _worker.start()
    return _worker


def stop_worker() -> None:
    global _worker
    if _worker is not None:
        _worker.stop()
        _worker = None
