"""P2 测试：解析管线（章节/分块/双栏顺序） + 索引检索问答全链（离线 mock）。"""
from __future__ import annotations

from app.adapters.parsers import pymupdf_pipeline as pp
from tests.conftest import fake_embed, make_pdf_bytes


# ---------------------------------------------------------------- 解析管线（纯函数层）
def test_en_sections_detected_and_graded_high():
    import os
    import tempfile

    from app.adapters.parsers import pymupdf_pipeline

    path = os.path.join(tempfile.mkdtemp(), "s.pdf")
    open(path, "wb").write(make_pdf_bytes("en_sections"))
    r = pymupdf_pipeline.parse_document(path)
    titles = [s["title"] for s in r["sections"]]
    assert any("Abstract" in t for t in titles)
    assert any("Introduction" in t for t in titles)
    assert any("References" in t for t in titles)
    assert r["quality"] == "high"
    # 每个 chunk 的页码锚点合法
    for c in r["chunks"]:
        assert 1 <= c["page_start"] <= 2 and 1 <= c["page_end"] <= 2
        assert c["token_count"] < 700


def test_two_column_reading_order():
    import tempfile, os
    from app.adapters.parsers import pymupdf_pipeline
    path = os.path.join(tempfile.mkdtemp(), "2col.pdf")
    open(path, "wb").write(make_pdf_bytes("two_col_sections"))
    r = pymupdf_pipeline.parse_document(path)
    titles = [s["title"] for s in r["sections"]]
    intro_i = next(i for i, t in enumerate(titles) if "Introduction" in t)
    method_i = next(i for i, t in enumerate(titles) if "Method" in t)
    # 双栏：左列 Introduction 必须排在右列 Method 之前
    assert intro_i < method_i
    # 正文行顺序同理
    all_text = "\n".join(c["text"] for c in r["chunks"])
    assert all_text.find("Left quilting column") < all_text.find("Right quilting column")


def test_chunk_does_not_cross_sections():
    import tempfile, os
    from app.adapters.parsers import pymupdf_pipeline
    path = os.path.join(tempfile.mkdtemp(), "s.pdf")
    open(path, "wb").write(make_pdf_bytes("en_sections"))
    r = pymupdf_pipeline.parse_document(path)
    # breadcrumb 含章节标题；Method 块不得包含 Introduction 文本
    method_chunks = [c for c in r["chunks"] if "Method" in c["breadcrumb"]]
    assert method_chunks, r["chunks"]
    assert all("Introduction" not in c["text"].split("\n")[0] for c in method_chunks)


# ---------------------------------------------------------------- 全链（DB + mock 模型）
def _run_jobs(n: int):
    from app.core.db import SessionLocal
    from app.modules.jobs import runner
    ran = 0
    with SessionLocal() as session:
        for _ in range(n):
            if runner.run_one(session) == 0:
                break
            ran += 1
    return ran


def test_full_pipeline_flow(client, monkeypatch):
    """导入 → metadata+parse 任务 → index 任务 → 检索/问答/证据定位。"""
    monkeypatch.setattr("app.adapters.model_adapter.embed", fake_embed)
    monkeypatch.setattr(
        "app.adapters.model_adapter.chat",
        lambda messages, **kw: " quilting 方法用于 delta 检索 [1]。",
    )

    resp = client.post(
        "/api/v1/papers/import-files",
        files={"files": ("sections.pdf", make_pdf_bytes("en_sections"), "application/pdf")},
        data={"on_duplicate": "skip"},
    )
    pid = resp.json()["items"][0]["paper_id"]

    # metadata → parse → index 三个任务
    assert _run_jobs(3) == 3

    doc = client.get(f"/api/v1/papers/{pid}/document").json()
    assert doc["parsed"] is True and doc["quality"] == "high"
    assert doc["chunk_count"] >= 4
    kinds = {s["kind"] for s in doc["sections"]}
    assert "abstract" in kinds and "references" in kinds

    # 混合检索：搜正文独有词
    sr = client.post("/api/v1/search",
                     json={"query": "quilting delta retrieval", "paper_id": pid}).json()
    assert sr["results"], sr
    top = sr["results"][0]
    assert top["page_start"] >= 1 and top["breadcrumb"]

    # 问答（chat 已 mock）+ 证据
    ar = client.post(f"/api/v1/papers/{pid}/ask", json={"question": "quilting 是什么?"}).json()
    assert "quilting" in ar["answer"]
    assert ar["evidence"] and ar["evidence"][0]["page_start"] >= 1

    # 证据定位：返回矩形（归一化坐标）
    ev = ar["evidence"][0]
    loc = client.get(f"/api/v1/papers/{pid}/chunks/{ev['chunk_id']}/locate").json()
    assert loc["locations"], loc
    for r in loc["locations"][0]["rects"]:
        assert 0 <= r[0] <= 1 and 0 <= r[1] <= 1


def test_ask_without_parse_returns_hint(client, monkeypatch):
    monkeypatch.setattr("app.adapters.model_adapter.embed", fake_embed)
    resp = client.post(
        "/api/v1/papers/import-identifier", json={"identifier": "10.1000/no-file-1"},
    )
    pid = resp.json()["paper_id"]
    ar = client.post(f"/api/v1/papers/{pid}/ask", json={"question": "x"}).json()
    assert ar["answer"].startswith("该论文尚未解析") or ar["answer"] == "未找到"


def test_ask_no_evidence_returns_not_found(client, monkeypatch):
    """无证据不回答：检索无命中 → 必须回答"未找到"。"""
    monkeypatch.setattr("app.adapters.model_adapter.embed", fake_embed)
    monkeypatch.setattr("app.adapters.model_adapter.chat",
                        lambda messages, **kw: "随便编造的内容")
    resp = client.post(
        "/api/v1/papers/import-files",
        files={"files": ("s.pdf", make_pdf_bytes("en_sections"), "application/pdf")},
        data={"on_duplicate": "skip"},
    )
    pid = resp.json()["items"][0]["paper_id"]
    _run_jobs(3)
    ar = client.post(f"/api/v1/papers/{pid}/ask",
                     json={"question": "完全不相关的量子洗衣机问题"}).json()
    assert ar["answer"] == "未找到" and ar["evidence"] == []


def test_parse_job_without_file_fails_transparently(client):
    """标识符导入（无文件）不自动派发解析；手动派发 → 任务失败且原因可见。"""
    resp = client.post(
        "/api/v1/papers/import-identifier", json={"identifier": "10.1000/no-file-2"},
    )
    pid = resp.json()["paper_id"]
    _run_jobs(2)
    # 设计行为：无文件 → 不自动入队 parse
    jobs = [j for j in client.get("/api/v1/jobs", params={"entity_id": pid}).json()
            if j["job_type"] == "parse"]
    assert jobs == []
    # 手动触发 → 失败 + 错误原因可见（失败透明原则）
    client.post(f"/api/v1/papers/{pid}/parse")
    _run_jobs(1)
    jobs = [j for j in client.get("/api/v1/jobs", params={"entity_id": pid}).json()
            if j["job_type"] == "parse"]
    assert jobs and jobs[0]["status"] == "failed"
    assert "文件" in (jobs[0]["error"] or {}).get("message", "")


def test_reparse_supersedes_old_version(client, monkeypatch):
    monkeypatch.setattr("app.adapters.model_adapter.embed", fake_embed)
    resp = client.post(
        "/api/v1/papers/import-files",
        files={"files": ("s2.pdf", make_pdf_bytes("two_col_sections"), "application/pdf")},
        data={"on_duplicate": "skip"},
    )
    pid = resp.json()["items"][0]["paper_id"]
    _run_jobs(3)
    doc1 = client.get(f"/api/v1/papers/{pid}/document").json()
    # 手动重解析
    client.post(f"/api/v1/papers/{pid}/parse")
    _run_jobs(2)  # parse + index
    doc2 = client.get(f"/api/v1/papers/{pid}/document").json()
    assert doc2["parsed_document_id"] != doc1["parsed_document_id"]


def test_search_and_ask_only_use_current_parse(client, monkeypatch):
    from app.core.db import SessionLocal
    from app.domain.models import PaperChunk
    monkeypatch.setattr('app.adapters.model_adapter.embed', fake_embed)
    monkeypatch.setattr('app.adapters.model_adapter.chat', lambda *a, **kw: 'quilting [1]')
    response = client.post('/api/v1/papers/import-files',
        files={'files': ('versions.pdf', make_pdf_bytes('en_sections'), 'application/pdf')},
        data={'on_duplicate': 'skip'})
    pid = response.json()['items'][0]['paper_id']
    _run_jobs(3)
    old = client.get(f'/api/v1/papers/{pid}/document').json()['parsed_document_id']
    client.post(f'/api/v1/papers/{pid}/parse'); _run_jobs(2)
    current = client.get(f'/api/v1/papers/{pid}/document').json()['parsed_document_id']
    with SessionLocal() as session:
        current_ids = {c.id for c in session.query(PaperChunk).filter_by(parsed_document_id=current)}
        old_ids = {c.id for c in session.query(PaperChunk).filter_by(parsed_document_id=old)}
    result = client.post('/api/v1/search', json={'query': 'quilting', 'paper_id': pid}).json()
    assert result['results']
    assert {h['chunk_id'] for h in result['results']} <= current_ids
    answer = client.post(f'/api/v1/papers/{pid}/ask', json={'question': 'quilting'}).json()
    assert answer['parsed_document_id'] == current
    assert answer['evidence'] and not ({e['chunk_id'] for e in answer['evidence']} & old_ids)


def test_model_mismatch_requires_reindex(client, monkeypatch):
    from app.core.db import SessionLocal
    from app.core.app_settings import KEY_EMBEDDING_MODEL, set_setting
    from app.domain.models import PaperChunk
    models = []
    def embed(texts, model=None):
        models.append(model)
        return fake_embed(texts, model)
    monkeypatch.setattr('app.adapters.model_adapter.embed', embed)
    response = client.post('/api/v1/papers/import-files',
        files={'files': ('model.pdf', make_pdf_bytes('en_sections'), 'application/pdf')},
        data={'on_duplicate': 'skip'})
    pid = response.json()['items'][0]['paper_id']; _run_jobs(3)
    with SessionLocal() as session:
        set_setting(session, KEY_EMBEDDING_MODEL, 'alternate-1024')
    result = client.post('/api/v1/search', json={'query': 'quilting', 'paper_id': pid})
    assert result.status_code == 503 and '重新索引' in result.text
    assert client.post(f'/api/v1/papers/{pid}/reindex').status_code == 200
    _run_jobs(1)
    assert client.post('/api/v1/search', json={'query': 'quilting', 'paper_id': pid}).status_code == 200
    assert models[-1] == 'alternate-1024'
    with SessionLocal() as session:
        from app.modules.retrieval.service import embedding_config
        assert {c.embedding_model for c in session.query(PaperChunk).filter_by(paper_id=pid)} == {embedding_config(session)[1]}
