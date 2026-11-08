"""数据库引擎与会话（P1 采用同步引擎：单用户本地应用，简单可靠优先）。"""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str | None = None):
    return create_engine(url or get_settings().database_url, pool_pre_ping=True)


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI 依赖：请求级会话。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_default_workspace(session: Session, name: str) -> None:
    """应用启动时保证存在一个默认工作区（研究工作区的顶层容器）。"""
    from app.domain.models import ResearchWorkspace

    row = session.query(ResearchWorkspace).filter_by(name=name).first()
    if row is None:
        session.add(ResearchWorkspace(name=name))
        session.commit()


def check_connection(url: str) -> bool:
    try:
        with create_engine(url).connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
