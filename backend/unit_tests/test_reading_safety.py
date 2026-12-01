"""Offline safety checks and card API tests; SQLite does not test pgvector ranking."""
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.routers.reading_cards import router
from app.core.db import Base, get_db
from app.domain.models import Paper, PaperFile, ParsedDocument, PaperChunk, ResearchWorkspace
from app.modules.reading_cards import service as cards
from app.modules.retrieval import service as retrieval
from app.modules.retrieval.validation import check_citations, validate_vectors


@compiles(TSVECTOR, "sqlite")
def sqlite_tsvector(_type, compiler, **kw):
    return "TEXT"


@pytest.fixture
def db():
    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        ws = ResearchWorkspace(name="test")
        session.add(ws); session.flush()
        session.add_all([Paper(id=1, workspace_id=ws.id, display_title="ViT", arxiv_id="2010.11929"),
                         Paper(id=2, workspace_id=ws.id, display_title="DeiT")])
        session.flush()
        file = PaperFile(sha256="a" * 64, original_filename="vit.pdf", size_bytes=10, storage_path="test.pdf")
        session.add(file); session.flush()
        parsed = ParsedDocument(paper_file_id=file.id, paper_id=1, pipeline="test", parser_version="1",
                                status="done", quality_grade="high", page_count=2, is_active=True)
        session.add(parsed); session.flush()
        session.add(PaperChunk(id=1, parsed_document_id=parsed.id, paper_id=1, chunk_index=0,
                              text="A patch is embedded into a token.", token_count=8,
                              page_start=2, page_end=2, char_start=0, char_end=34, breadcrumb="Method"))
        session.commit()
        yield session
    engine.dispose()


@pytest.fixture
def client(db):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as c:
        yield c


def test_card_save_reload_export_and_conflict(client, db):
    url = "/api/v1/papers/1/reading-card"
    assert client.get(url).json()["revision"] == 0
    payload = {"revision": 0, "notes": {"method": "我的理解"},
               "ai_drafts": {"method": "AI 草稿 [1]"}, "evidence": {"method": [1]},
               "review_date": "2026-12-05"}
    response = client.put(url, json=payload)
    assert response.status_code == 200, response.text
    card = response.json()
    assert card["revision"] == 1
    assert card["notes"]["method"] != card["ai_drafts"]["method"]
    assert card["evidence"]["method"][0]["quote"] == "A patch is embedded into a token."
    db.expire_all()
    reloaded = client.get(url).json()
    # SQLite drops timezone offsets; production PostgreSQL retains them.
    assert {k: v for k, v in reloaded.items() if k != "updated_at"} == {
        k: v for k, v in card.items() if k != "updated_at"}
    assert client.put(url, json=payload).status_code == 409
    md = client.get(url + ".md")
    assert "https://arxiv.org/abs/2010.11929" in md.text
    assert "AI 草稿（未自动采纳）" in md.text and "解析版本" in md.text
    assert md.headers["content-disposition"].endswith(".md")


def test_evidence_ownership_validation_and_removed_papers(client, db):
    payload = {"revision": 0, "evidence": {"experiment": [1]}}
    assert client.put("/api/v1/papers/2/reading-card", json=payload).status_code == 422
    assert client.get("/api/v1/papers/999/reading-card").status_code == 404
    assert client.put("/api/v1/papers/1/reading-card", json={"revision": 0, "notes": {"typo": "x"}}).status_code == 422
    assert client.put("/api/v1/papers/1/reading-card", json={"revision": 0, "review_date": "not-a-date"}).status_code == 422
    db.get(Paper, 1).deleted_at = cards.utcnow(); db.commit()
    assert client.get("/api/v1/papers/1/reading-card.md").status_code == 404


def test_comparison_excludes_ai_and_escapes_table(client):
    client.put("/api/v1/papers/1/reading-card", json={
        "revision": 0, "notes": {"method": "a|b\nc"}, "ai_drafts": {"method": "unaccepted draft"}})
    url = "/api/v1/reading-cards/compare"
    response = client.get(url, params=[("paper_ids", 1), ("paper_ids", 2)])
    assert response.status_code == 200 and len(response.json()["items"]) == 2
    md = client.get(url + ".md", params=[("paper_ids", 1), ("paper_ids", 2)]).text
    assert "a\\|b<br>c" in md and "unaccepted draft" not in md
    assert "未填写" in md
    assert client.get(url, params={"paper_ids": 1}).status_code == 422


def test_card_keeps_original_evidence_after_reparse(client, db):
    client.put("/api/v1/papers/1/reading-card", json={"revision": 0, "evidence": {"method": [1]}})
    chunk = db.get(PaperChunk, 1)
    db.get(ParsedDocument, chunk.parsed_document_id).is_active = False
    db.commit(); db.expire_all()
    ref = client.get("/api/v1/papers/1/reading-card").json()["evidence"]["method"][0]
    assert ref["chunk_id"] == 1 and ref["page_start"] == 2 and ref["paper_file_id"] == 1


@pytest.mark.parametrize("answer,status,indices", [
    ("没有引用", "invalid", []), ("错误 [99]", "invalid", []),
    ("部分正确 [1] 错误 [999]", "invalid", []), ("错误 [0]", "invalid", []),
    ("有据可查 [2]", "valid", [2]), ("未找到。", "not_found", []),
])
def test_citations_are_not_inferred_from_candidates(answer, status, indices):
    result = check_citations(answer, [{"index": 1}, {"index": 2}])
    assert result["citation_status"] == status
    assert [r["index"] for r in result["evidence"]] == indices


@pytest.mark.parametrize("vectors,count", [([], 1), ([[1.0] * 512], 1),
    ([[float('nan')] * 1024], 1), ([[0.0] * 1024], 1)])
def test_bad_vectors_rejected(vectors, count):
    with pytest.raises(RuntimeError):
        validate_vectors(vectors, count)


@pytest.mark.parametrize("scope", [{"paper_id": 7}, {"paper_ids": [7, 8]},
                                   {"parsed_document_id": 42}, {}])
def test_hybrid_scope_model_and_sparse_provenance(monkeypatch, scope):
    session = MagicMock()
    hit = {"id": 1, "paper_id": 7, "page_start": 1, "page_end": 1,
           "breadcrumb": "Method", "text": "patch", "dist": 0.9}
    check, dense, sparse = MagicMock(), MagicMock(), MagicMock()
    check.scalar_one.return_value = 0
    dense.mappings.return_value.all.return_value = [hit]
    sparse.mappings.return_value.all.return_value = [{**hit, "rank": 1}]
    session.execute.side_effect = [check, dense, sparse]
    monkeypatch.setattr(retrieval, "get_setting", lambda *_: "chosen-model")
    monkeypatch.setattr(retrieval.model_adapter, "get_profile", lambda _: SimpleNamespace(
        name="ollama-embed", model="default-model", base_url="http://localhost/v1"))
    embed = MagicMock(return_value=[[1.0] * 1024])
    monkeypatch.setattr(retrieval.model_adapter, "embed", embed)
    hits = retrieval.hybrid_search(session, "ViT (patch): 'token' & ?", **scope)
    embed.assert_called_once_with(["ViT (patch): 'token' & ?"], model="chosen-model")
    assert hits[0]["sparse_match"] is True and hits[0]["dist"] == 0.9
    for call in session.execute.call_args_list:
        sql = str(call.args[0])
        assert "p.is_active = true" in sql and "dv.is_current = true" in sql
        assert "pa.deleted_at IS NULL" in sql
        for key, value in scope.items():
            assert call.args[1][key] == value


def test_mixed_model_index_refused_before_query_embedding(monkeypatch):
    session = MagicMock()
    session.execute.return_value.scalar_one.return_value = 2
    monkeypatch.setattr(retrieval, "embedding_config", lambda _: ("new", "new@ollama"))
    embed = MagicMock()
    monkeypatch.setattr(retrieval.model_adapter, "embed", embed)
    with pytest.raises(RuntimeError, match="重新索引"):
        retrieval.hybrid_search(session, "patch", paper_id=1)
    embed.assert_not_called()


def test_stream_has_no_final_evidence_for_invalid_answer(monkeypatch):
    monkeypatch.setattr(retrieval, "prepare_ask", lambda *a, **kw: {
        "ok": True, "context": "x", "evidence": [{"index": 1}], "parsed_document_id": 1})
    monkeypatch.setattr(retrieval, "get_setting", lambda *a: None)
    monkeypatch.setattr(retrieval.model_adapter, "chat_stream", lambda *a, **kw: iter(["uncited answer"]))
    events = list(retrieval.ask_stream(None, 1, "question"))
    first = json.loads(events[0].split("data: ")[1])
    final = json.loads(events[-2].split("data: ")[1])
    assert first["evidence"] == [] and first["candidate_evidence"]
    assert final["citation_status"] == "invalid" and final["evidence"] == []
    assert "uncited answer" not in final["answer_override"]


def test_stream_unparsed_hint_uses_answer_override(monkeypatch):
    monkeypatch.setattr(retrieval, "prepare_ask", lambda *a, **kw: {
        "ok": False, "reason": "请先解析", "parsed_document_id": None})
    monkeypatch.setattr(retrieval, "get_setting", lambda *a: None)
    event = next(retrieval.ask_stream(None, 1, "question"))
    assert json.loads(event.split("data: ")[1])["answer_override"] == "请先解析"


def test_ai_draft_keeps_numbered_sources_independent_from_personal_notes(client):
    url = '/api/v1/papers/1/reading-card'
    response = client.put(url, json={
        'revision': 0, 'notes': {'method': 'my own interpretation'},
        'ai_drafts': {'method': 'token embedding [2]'},
        'ai_evidence': {'method': [{'index': 2, 'chunk_id': 1}]},
    })
    assert response.status_code == 200, response.text
    card = response.json()
    assert card['evidence'] == {}
    assert card['ai_evidence']['method'][0]['index'] == 2
    assert card['ai_evidence']['method'][0]['parsed_document_id'] == 1
    md = client.get(url + '.md').text
    assert '[2] 第 2' in md and 'A patch is embedded into a token.' in md
    foreign = client.put('/api/v1/papers/2/reading-card', json={
        'revision': 0, 'ai_evidence': {'method': [{'index': 2, 'chunk_id': 1}]}})
    assert foreign.status_code == 422
