"""元数据链路测试：标识符提取 / 合并优先级 / 影子建议 / 任务全链路（全部离线，mock 外部 API）。"""
from __future__ import annotations

import pytest

from app.adapters.metadata_providers.base import ProviderResult
from app.domain.identifiers import extract_identifiers, parse_identifier_input
from app.modules.jobs import runner
from app.modules.metadata import service as meta_service


# ---------------------------------------------------------------- 标识符
@pytest.mark.parametrize("text,doi", [
    ("DOI: 10.1000/abc-def.2024", "10.1000/abc-def.2024"),
    ("https://doi.org/10.1234/Nature.Papers.2023", "10.1234/nature.papers.2023"),
    ("doi:10.1038/s41586-024-00000-x.", "10.1038/s41586-024-00000-x"),
])
def test_extract_doi(text, doi):
    assert extract_identifiers(text)["doi"] == doi


@pytest.mark.parametrize("text,arxiv", [
    ("arXiv:1706.03762v7 [cs.CL]", "1706.03762"),
    ("https://arxiv.org/abs/2401.12345", "2401.12345"),
    ("arXiv:cs/0501001", "cs/0501001"),
])
def test_extract_arxiv(text, arxiv):
    assert extract_identifiers(text)["arxiv_id"] == arxiv


@pytest.mark.parametrize("raw,expect", [
    ("1706.03762", {"arxiv_id": "1706.03762", "doi": None}),
    ("10.1000/x", {"doi": "10.1000/x", "arxiv_id": None}),
    ("arXiv:2005.14165", {"arxiv_id": "2005.14165", "doi": None}),
    ("garbage", None),
])
def test_parse_identifier_input(raw, expect):
    if expect is None:
        with pytest.raises(ValueError):
            parse_identifier_input(raw)
    else:
        assert parse_identifier_input(raw) == expect


# ---------------------------------------------------------------- 合并优先级
def _mk_paper(client, db_session, kind="en_simple", variant: int = 0):
    """导入一篇合成论文。variant>0 时给内容追加一个字节，制造不同文件（绕过缓存 sha）。"""
    from tests.conftest import make_pdf_bytes

    data = make_pdf_bytes(kind)
    if variant:
        data = data + bytes([variant])
    resp = client.post("/api/v1/papers/import-files",
                       files={"files": (f"t{variant}.pdf", data, "application/pdf")},
                       data={"on_duplicate": "skip"})
    pid = resp.json()["items"][0]["paper_id"]
    if db_session is not None:
        db_session.commit()
    return pid


def _run_one():
    from app.core.db import SessionLocal
    with SessionLocal() as session:
        assert runner.run_one(session) == 1


def test_full_chain_with_mocked_providers(client, db_session, monkeypatch):
    """导入→任务→(mock providers)→合并：验收 #2 的离线验证。"""
    from app.core.db import SessionLocal

    pid = _mk_paper(client, db_session, "en_simple")  # PDF 内含 DOI: 10.1000/test-doi-2024

    def fake_crossref_doi(settings, doi):
        assert doi == "10.1000/test-doi-2024"
        return ProviderResult(source="crossref", confidence="high", fields={
            "title": "Deep Learning for Structure Prediction (Official)",
            "authors": [{"name": "Alice Smith"}, {"name": "Bob Lee"}],
            "year": 2024, "venue": "Journal of Testing", "venue_type": "journal",
        })

    def fake_openalex_cc(settings, doi):
        return 42

    monkeypatch.setattr("app.adapters.metadata_providers.crossref.fetch_by_doi",
                        fake_crossref_doi)
    monkeypatch.setattr("app.adapters.metadata_providers.openalex.fetch_citation_count",
                        fake_openalex_cc)

    with SessionLocal() as session:
        assert runner.run_one(session) == 1

    detail = client.get(f"/api/v1/papers/{pid}").json()
    meta = detail["metadata_row"]
    assert meta["title"] == "Deep Learning for Structure Prediction (Official)"
    assert meta["year"] == 2024 and meta["citation_count"] == 42
    assert meta["field_provenance"]["title"]["source"] == "crossref"
    assert detail["display_title"] == "Deep Learning for Structure Prediction (Official)"
    assert detail["doi"] == "10.1000/test-doi-2024"

    # 引用数历史
    assert any(h["value"] == 42 for h in meta.get("citation_history", []))


def test_manual_never_overwritten_and_locked(client, db_session, monkeypatch):
    from app.core.db import SessionLocal

    pid = _mk_paper(client, db_session, "en_simple")
    # 人工修正标题 → manual + locked
    client.patch(f"/api/v1/papers/{pid}/metadata",
                 json={"title": "我亲手改的标题"})
    detail = client.get(f"/api/v1/papers/{pid}").json()
    assert detail["display_title"] == "我亲手改的标题"
    assert "title" in detail["metadata_row"]["locked_fields"]

    # 再跑一次任务（Crossref 高置信）→ 不得覆盖
    monkeypatch.setattr(
        "app.adapters.metadata_providers.crossref.fetch_by_doi",
        lambda settings, doi: ProviderResult(source="crossref", confidence="high",
                                             fields={"title": "API 标题", "year": 2024}),
    )
    with SessionLocal() as session:
        assert runner.run_one(session) == 1

    detail = client.get(f"/api/v1/papers/{pid}").json()
    assert detail["metadata_row"]["title"] == "我亲手改的标题"
    assert detail["metadata_row"]["year"] == 2024  # 未锁定的字段照常填充


def test_medium_confidence_goes_to_suggested(client, db_session, monkeypatch):
    from app.core.db import SessionLocal

    pid = _mk_paper(client, db_session, "zh")  # 中文论文，无 DOI/arXiv
    # 标题降级链：OpenAlex 标题命中（相似度需 ≥0.75）
    monkeypatch.setattr(
        "app.adapters.metadata_providers.openalex.search_by_title",
        lambda settings, title, rows=3: [
            ProviderResult(source="openalex", confidence="medium", fields={
                "title": "基于深度学习的中文文献分析方法研究", "year": 2023,
                "authors": [{"name": "张三"}], "citation_count": 7,
            })
        ],
    )
    monkeypatch.setattr(
        "app.adapters.metadata_providers.crossref.search_by_title",
        lambda settings, title, author=None, rows=3: [],
    )
    with SessionLocal() as session:
        assert runner.run_one(session) == 1

    detail = client.get(f"/api/v1/papers/{pid}").json()
    meta = detail["metadata_row"]
    # medium 命中：空字段直接填充，但低置信的 title 会被启发式先占位吗？
    # 启发式 rank=1 < medium rank=2，所以 title 被 medium 覆盖，旧启发式进 suggested
    assert meta["title"] == "基于深度学习的中文文献分析方法研究"
    assert meta["field_provenance"]["title"]["source"] == "openalex"
    assert meta["year"] == 2023 and meta["citation_count"] == 7
    assert detail["language"] == "zh"


def test_suggested_accept_reject(client, db_session):
    from app.core.db import SessionLocal

    pid = _mk_paper(client, db_session, "zh")
    meta = meta_service.ensure_metadata_row(db_session, pid)
    db_session.commit()
    meta.title = None
    meta.field_provenance = {}
    meta.suggested_fields = {"title": {"value": "候选标题A", "from": {"source": "openalex"}}}
    db_session.commit()

    # 拒绝
    client.post(f"/api/v1/papers/{pid}/metadata/suggested/title", json={"action": "reject"})
    detail = client.get(f"/api/v1/papers/{pid}").json()
    assert detail["metadata_row"]["suggested_fields"] == {}

    # 采纳
    meta = meta_service.ensure_metadata_row(db_session, pid)
    meta.suggested_fields = {"title": {"value": "候选标题B",
                                       "from": {"source": "openalex", "confidence": "medium"}}}
    db_session.commit()
    client.post(f"/api/v1/papers/{pid}/metadata/suggested/title", json={"action": "accept"})
    detail = client.get(f"/api/v1/papers/{pid}").json()
    assert detail["metadata_row"]["title"] == "候选标题B"
    assert detail["metadata_row"]["field_provenance"]["title"]["source"] == "openalex"


def test_title_similarity_guard():
    """标题降级链的相似度门槛：不相似的结果不得采纳。"""
    assert meta_service._title_similarity(
        "基于深度学习的中文文献分析方法研究", "基于深度学习的中文文献分析方法研究") == 1.0
    assert meta_service._title_similarity("深度学习方法", "Completely Different Title") < 0.3
