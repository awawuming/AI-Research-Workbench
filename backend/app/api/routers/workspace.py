"""工作区 API：/api/v1/topics、/api/v1/tags。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.workspace import service as workspace_service

router = APIRouter(tags=["workspace"])


class TopicIn(BaseModel):
    name: str
    description: str | None = None
    color: str | None = None


class TopicPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    color: str | None = None
    sort_key: int | None = None


class PapersIn(BaseModel):
    paper_ids: list[int]


class TagsIn(BaseModel):
    names: list[str]


def _topic_out(t) -> dict:
    return {"id": t.id, "name": t.name, "description": t.description,
            "color": t.color, "sort_key": t.sort_key}


@router.get("/topics")
def list_topics(db: Session = Depends(get_db)):
    return [_topic_out(t) for t in workspace_service.list_topics(db)]


@router.post("/topics")
def create_topic(body: TopicIn, db: Session = Depends(get_db)):
    try:
        t = workspace_service.create_topic(
            db, name=body.name.strip(), description=body.description, color=body.color
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return _topic_out(t)


@router.patch("/topics/{topic_id}")
def patch_topic(topic_id: int, body: TopicPatch, db: Session = Depends(get_db)):
    try:
        t = workspace_service.update_topic(db, topic_id, **body.model_dump())
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return _topic_out(t)


@router.delete("/topics/{topic_id}")
def delete_topic(topic_id: int, db: Session = Depends(get_db)):
    try:
        workspace_service.delete_topic(db, topic_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"ok": True}


@router.post("/topics/{topic_id}/papers")
def add_papers(topic_id: int, body: PapersIn, db: Session = Depends(get_db)):
    try:
        added = workspace_service.add_papers_to_topic(db, topic_id, body.paper_ids)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"added": added}


@router.delete("/topics/{topic_id}/papers/{paper_id}")
def remove_paper(topic_id: int, paper_id: int, db: Session = Depends(get_db)):
    try:
        workspace_service.remove_paper_from_topic(db, topic_id, paper_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"ok": True}


# ---------------------------------------------------------------- tags
@router.get("/tags")
def list_tags(db: Session = Depends(get_db)):
    return [{"id": t.id, "name": t.name} for t in workspace_service.list_tags(db)]


@router.post("/tags")
def create_tag(body: dict, db: Session = Depends(get_db)):
    name = (body or {}).get("name", "").strip()
    if not name:
        raise HTTPException(422, "name 不能为空")
    try:
        t = workspace_service.create_tag(db, name)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"id": t.id, "name": t.name}


@router.delete("/tags/{tag_id}")
def delete_tag(tag_id: int, db: Session = Depends(get_db)):
    try:
        workspace_service.delete_tag(db, tag_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"ok": True}


@router.post("/papers/{paper_id}/tags")
def tag_paper(paper_id: int, body: TagsIn, db: Session = Depends(get_db)):
    tags = workspace_service.add_tags_to_paper(db, paper_id, body.names)
    return {"tags": [{"id": t.id, "name": t.name} for t in tags]}


@router.delete("/papers/{paper_id}/tags/{tag_id}")
def untag_paper(paper_id: int, tag_id: int, db: Session = Depends(get_db)):
    try:
        workspace_service.remove_tag_from_paper(db, paper_id, tag_id)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"ok": True}
