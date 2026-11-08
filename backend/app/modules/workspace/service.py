"""工作区服务：Topic / 标签 / 默认工作区解析（ARCHITECTURE 模块 4）。"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain.models import Paper, PaperTag, PaperTopic, ResearchTopic, ResearchWorkspace, Tag


def get_default_workspace(session: Session) -> ResearchWorkspace:
    name = get_settings().default_workspace_name
    ws = session.scalar(select(ResearchWorkspace).where(ResearchWorkspace.name == name))
    if ws is None:
        ws = ResearchWorkspace(name=name)
        session.add(ws)
        session.flush()
    return ws


# ---------------------------------------------------------------- topics
def list_topics(session: Session) -> list[ResearchTopic]:
    return list(session.query(ResearchTopic).order_by(ResearchTopic.sort_key, ResearchTopic.id))


def create_topic(session: Session, *, name: str, description: str | None = None,
                 color: str | None = None) -> ResearchTopic:
    ws = get_default_workspace(session)
    exists = session.scalar(
        select(ResearchTopic).where(
            ResearchTopic.workspace_id == ws.id, ResearchTopic.name == name
        )
    )
    if exists is not None:
        raise ValueError(f"主题已存在: {name}")
    topic = ResearchTopic(workspace_id=ws.id, name=name, description=description, color=color)
    session.add(topic)
    session.commit()
    session.refresh(topic)
    return topic


def update_topic(session: Session, topic_id: int, **fields) -> ResearchTopic:
    topic = session.get(ResearchTopic, topic_id)
    if topic is None:
        raise LookupError("主题不存在")
    for k in ("name", "description", "color", "sort_key"):
        if fields.get(k) is not None:
            setattr(topic, k, fields[k])
    session.commit()
    session.refresh(topic)
    return topic


def delete_topic(session: Session, topic_id: int) -> None:
    topic = session.get(ResearchTopic, topic_id)
    if topic is None:
        raise LookupError("主题不存在")
    # 成员关系删除，论文本体不动
    session.query(PaperTopic).filter(PaperTopic.topic_id == topic_id).delete()
    session.delete(topic)
    session.commit()


def add_papers_to_topic(session: Session, topic_id: int, paper_ids: list[int]) -> int:
    topic = session.get(ResearchTopic, topic_id)
    if topic is None:
        raise LookupError("主题不存在")
    added = 0
    for pid in paper_ids:
        if session.get(Paper, pid) is None:
            continue
        exists = session.get(PaperTopic, (pid, topic_id))
        if exists is None:
            session.add(PaperTopic(paper_id=pid, topic_id=topic_id))
            session.flush()  # 立即落库，避免同批次内重复 add 同一主键
            added += 1
    session.commit()
    return added


def remove_paper_from_topic(session: Session, topic_id: int, paper_id: int) -> None:
    row = session.get(PaperTopic, (paper_id, topic_id))
    if row is None:
        raise LookupError("该论文不在此主题中")
    session.delete(row)
    session.commit()


# ---------------------------------------------------------------- tags
def list_tags(session: Session) -> list[Tag]:
    return list(session.query(Tag).order_by(Tag.name))


def create_tag(session: Session, name: str) -> Tag:
    exists = session.scalar(select(Tag).where(Tag.name == name))
    if exists is not None:
        raise ValueError(f"标签已存在: {name}")
    tag = Tag(name=name)
    session.add(tag)
    session.commit()
    session.refresh(tag)
    return tag


def delete_tag(session: Session, tag_id: int) -> None:
    tag = session.get(Tag, tag_id)
    if tag is None:
        raise LookupError("标签不存在")
    session.query(PaperTag).filter(PaperTag.tag_id == tag_id).delete()
    session.delete(tag)
    session.commit()


def add_tags_to_paper(session: Session, paper_id: int, names: list[str]) -> list[Tag]:
    """按名字打标签（不存在则创建）。"""
    result: list[Tag] = []
    for name in {n.strip() for n in names if n.strip()}:
        tag = session.scalar(select(Tag).where(Tag.name == name))
        if tag is None:
            tag = Tag(name=name)
            session.add(tag)
            session.flush()
        if session.get(PaperTag, (paper_id, tag.id)) is None:
            session.add(PaperTag(paper_id=paper_id, tag_id=tag.id))
        result.append(tag)
    session.commit()
    return result


def remove_tag_from_paper(session: Session, paper_id: int, tag_id: int) -> None:
    row = session.get(PaperTag, (paper_id, tag_id))
    if row is None:
        raise LookupError("该论文没有此标签")
    session.delete(row)
    session.commit()
