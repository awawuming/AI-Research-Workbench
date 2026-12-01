"""API v1 路由聚合（/api/v1 下）。

路由层 = 编排点（ARCHITECTURE §4 注）：可 import 任何 service；模块间互相不 import。
"""
from fastapi import APIRouter

from app.api.routers import documents, export, jobs, metadata, models, reading, workspace
from app.api.routers import reading_cards
from app.api.routers import citations
from app.api.routers import analysis

api_router = APIRouter()
api_router.include_router(documents.router)
api_router.include_router(metadata.router)
api_router.include_router(reading.router)
api_router.include_router(reading_cards.router)
api_router.include_router(citations.router)
api_router.include_router(analysis.router)
api_router.include_router(models.router)
api_router.include_router(workspace.router)
api_router.include_router(jobs.router)
api_router.include_router(export.router)
