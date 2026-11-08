"""模型选择 API：列出本地 Ollama 模型 / 切换激活模型（跨重启持久化）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.adapters import model_adapter
from app.core.app_settings import KEY_CHAT_MODEL, KEY_EMBEDDING_MODEL, get_setting, set_setting
from app.core.db import get_db

router = APIRouter(prefix="/models", tags=["models"])


@router.get("")
def list_models(db: Session = Depends(get_db)):
    """下拉框数据源：Ollama 已装模型 + 当前激活值（无设置时回落 providers.yaml 默认）。"""
    ollama_models = model_adapter.list_ollama_models()
    chat_profile = model_adapter.get_profile("chat")
    embed_profile = model_adapter.get_profile("embedding")
    return {
        "ollama_online": bool(ollama_models),
        "chat_models": [m["name"] for m in ollama_models],
        "active_chat_model": get_setting(db, KEY_CHAT_MODEL) or chat_profile.model,
        "profile_chat_model": chat_profile.model,
        "profile_chat_kind": chat_profile.name,
        "embedding_model": get_setting(db, KEY_EMBEDDING_MODEL) or embed_profile.model,
    }


class ActiveModelIn(BaseModel):
    kind: str        # chat | embedding
    model: str


@router.put("/active")
def set_active_model(body: ActiveModelIn, db: Session = Depends(get_db)):
    if body.kind == "embedding":
        raise HTTPException(422, "切换 embedding 模型需要全量重索引，暂未开放（P2 后续）")
    if body.kind != "chat":
        raise HTTPException(422, "kind 仅支持 chat")

    ollama_models = model_adapter.list_ollama_models()
    if ollama_models and body.model not in [m["name"] for m in ollama_models]:
        raise HTTPException(422, f"Ollama 中没有模型 {body.model}")
    set_setting(db, KEY_CHAT_MODEL, body.model)
    return {"active_chat_model": body.model}
