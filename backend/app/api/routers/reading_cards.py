from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.modules.reading_cards import service

router = APIRouter(tags=["reading-cards"])
CardField = Literal["problem", "method", "objective", "shapes", "experiment", "limitations", "questions", "retelling"]
Text = Annotated[str, Field(max_length=20000)]
Refs = Annotated[list[Annotated[int, Field(gt=0)]], Field(max_length=20)]


class DraftRef(BaseModel):
    index: int = Field(gt=0)
    chunk_id: int = Field(gt=0)


class CardIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    notes: dict[CardField, Text] = Field(default_factory=dict)
    ai_drafts: dict[CardField, Text] = Field(default_factory=dict)
    ai_evidence: dict[CardField, Annotated[list[DraftRef], Field(max_length=20)]] = Field(default_factory=dict)
    evidence: dict[CardField, Refs] = Field(default_factory=dict)
    review_date: date | None = None
    revision: int = Field(ge=0)


def translate_error(exc):
    if isinstance(exc, LookupError):
        return HTTPException(404, str(exc))
    return HTTPException(409 if isinstance(exc, service.ConflictError) else 422, str(exc))


@router.get("/papers/{paper_id}/reading-card")
def get_card(paper_id: int, db: Session = Depends(get_db)):
    try:
        return service.get_card(db, paper_id)
    except LookupError as exc:
        raise translate_error(exc) from exc


@router.put("/papers/{paper_id}/reading-card")
def put_card(paper_id: int, body: CardIn, db: Session = Depends(get_db)):
    try:
        return service.save_card(db, paper_id, body.model_dump(mode="json"))
    except (LookupError, ValueError) as exc:
        db.rollback()
        raise translate_error(exc) from exc


@router.get("/papers/{paper_id}/reading-card.md")
def export_card(paper_id: int, db: Session = Depends(get_db)):
    try:
        md = service.markdown_card(db, paper_id)
    except LookupError as exc:
        raise translate_error(exc) from exc
    return Response(md, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=paper-{paper_id}-reading.md"})


PaperIds = Annotated[list[int], Query(min_length=2, max_length=10)]


@router.get("/reading-cards/compare")
def compare(paper_ids: PaperIds, db: Session = Depends(get_db)):
    try:
        return {"items": service.compare_cards(db, paper_ids)}
    except LookupError as exc:
        raise translate_error(exc) from exc


@router.get("/reading-cards/compare.md")
def export_compare(paper_ids: PaperIds, db: Session = Depends(get_db)):
    try:
        md = service.markdown_comparison(service.compare_cards(db, paper_ids))
    except LookupError as exc:
        raise translate_error(exc) from exc
    return Response(md, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=paper-comparison.md"})
