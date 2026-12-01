"""FastAPI 应用入口。

启动：uvicorn app.main:app --host 127.0.0.1 --port 8601（见 scripts/）。
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.v1 import api_router
from app.core.config import get_settings
from app.core.db import SessionLocal, check_connection, engine, ensure_default_workspace
from app.modules.jobs import runner

logger = logging.getLogger("arw")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    if not check_connection(settings.database_url):
        logger.error("数据库连接失败：%s —— 请先 docker compose up -d（项目根目录）", settings.database_url)
    else:
        with SessionLocal() as session:
            ensure_default_workspace(session, settings.default_workspace_name)
    worker = runner.start_worker()
    if worker:
        logger.info("任务 worker 已启动")
    yield
    runner.stop_worker()


app = FastAPI(title="AI Research Workbench", version="0.3.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api/v1")


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Do not echo request bodies containing API keys in validation errors.
    return JSONResponse(status_code=422, content={'detail': [
        {'loc': list(error['loc']), 'msg': error['msg'], 'type': error['type']} for error in exc.errors()]})


@app.get("/api/v1/health")
def health():
    settings = get_settings()
    return {
        "status": "ok",
        "db": check_connection(settings.database_url),
        "data_dir": str(settings.data_dir),
    }
