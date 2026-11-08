"""运行时设置（app_setting 表）：模型选择等跨重启的轻量配置。

约束：只存字符串值；写入即提交（调用方控制事务时传 commit=False）。
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.domain.models import AppSetting

KEY_CHAT_MODEL = "chat_model"
KEY_EMBEDDING_MODEL = "embedding_model"


def get_setting(session: Session, key: str, default: str | None = None) -> str | None:
    row = session.get(AppSetting, key)
    return row.value if row is not None else default


def set_setting(session: Session, key: str, value: str, *, commit: bool = True) -> None:
    row = session.get(AppSetting, key)
    if row is None:
        session.add(AppSetting(key=key, value=value))
    else:
        row.value = value
    if commit:
        session.commit()
