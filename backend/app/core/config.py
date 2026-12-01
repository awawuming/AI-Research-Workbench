"""应用配置：pydantic-settings，从环境变量 / backend/.env 读取。

命名约定：环境变量前缀 ARW_，如 ARW_DATABASE_URL。
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent  # backend/


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ARW_", env_file=BACKEND_DIR / ".env", extra="ignore"
    )

    # --- 数据库 ---
    database_url: str = "postgresql+psycopg://arw:arw@localhost:5433/arw"
    # 测试专用：pytest 通过环境变量切换到 arw_test
    database_url_test: str = "postgresql+psycopg://arw:arw@localhost:5433/arw_test"

    # --- 文件存储（DATA-MODEL §3：blobs 只读 / derived / exports / backups） ---
    data_dir: Path = BACKEND_DIR.parent / "data"
    providers_file: Path | None = None

    # --- HTTP 服务 ---
    host: str = "127.0.0.1"
    port: int = 8601
    cors_origins: list[str] = ["http://localhost:5174", "http://127.0.0.1:5174", "http://localhost:5173", "http://127.0.0.1:5173"]

    # --- 外部元数据 API（polite pool：Crossref 要求可联系邮箱） ---
    metadata_mailto: str = "researcher@example.com"
    metadata_timeout_seconds: float = 12.0
    metadata_max_retries: int = 1

    # --- 任务系统 ---
    worker_enabled: bool = True
    worker_poll_interval: float = 0.5
    job_history_keep_days: int = 90

    # --- 问答相关性闸门（P2）：dense 余弦距离超过该值视为无证据（bge-m3 经验值） ---
    ask_relevance_max_dist: float = 0.95

    # --- 杂项 ---
    default_workspace_name: str = "默认工作区"


@lru_cache
def get_settings() -> Settings:
    return Settings()
