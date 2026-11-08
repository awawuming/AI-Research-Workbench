"""Alembic 迁移 up/down 回环测试（验收标准 #4）。

在独立的 arw_migrate 库上执行（不与 API 测试的 create_all schema 冲突）。
"""
from __future__ import annotations

import os

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MIGRATE_DB_URL = "postgresql+psycopg://arw:arw@localhost:5433/arw_migrate"


def _ensure_db() -> None:
    admin = create_engine(
        "postgresql+psycopg://arw:arw@localhost:5433/postgres",
        isolation_level="AUTOCOMMIT",
    )
    with admin.connect() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname='arw_migrate'")
        ).scalar()
        if not exists:
            conn.execute(text("CREATE DATABASE arw_migrate"))
    admin.dispose()


def _cfg() -> Config:
    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
    return cfg


def test_migrations_roundtrip(monkeypatch):
    _ensure_db()
    monkeypatch.setenv("ARW_DATABASE_URL", MIGRATE_DB_URL)
    cfg = _cfg()
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
