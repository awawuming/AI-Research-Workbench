"""pytest 全局夹具。

要点：必须在导入 app 之前设置环境变量（Settings 是 lru_cache 单例）。
- 独立测试库 arw_test（不碰开发库 arw）
- 数据目录用临时目录
- 关闭后台 worker（测试内手动 run_one 控制任务执行）
"""
from __future__ import annotations

import os
import tempfile

# ---- 环境变量必须在任何 app 导入之前 ----
os.environ["ARW_DATABASE_URL"] = "postgresql+psycopg://arw:arw@localhost:5433/arw_test"
os.environ["ARW_WORKER_ENABLED"] = "false"
_TEST_DATA_DIR = tempfile.mkdtemp(prefix="arw_test_data_")
os.environ["ARW_DATA_DIR"] = _TEST_DATA_DIR

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

TEST_DB_URL = os.environ["ARW_DATABASE_URL"]


def _ensure_test_db() -> None:
    admin = create_engine(
        "postgresql+psycopg://arw:arw@localhost:5433/postgres",
        isolation_level="AUTOCOMMIT",
    )
    with admin.connect() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname='arw_test'")
        ).scalar()
        if not exists:
            conn.execute(text("CREATE DATABASE arw_test"))
    admin.dispose()


_ensure_test_db()

from app.core.db import Base, SessionLocal, engine  # noqa: E402
from app.domain.models import (  # noqa: E402
    DocumentVersion,
    Paper,
    PaperFile,
    PaperMetadata,
    PaperTag,
    PaperTopic,
    ProcessingJob,
    ResearchTopic,
    ResearchWorkspace,
    Tag,
)
from app.main import app  # noqa: E402
from app.modules.jobs import runner  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _create_schema():
    Base.metadata.create_all(engine)
    runner._default_handlers()  # 注册任务处理器（worker 线程被禁用）
    yield


@pytest.fixture(autouse=True)
def _offline_providers(monkeypatch):
    """默认让全部外部元数据 API 变成离线 no-op（单个测试可再覆盖）。

    保证 pytest 全程零真实网络（R14：外部不可用不影响测试速度与稳定性）。
    """
    monkeypatch.setattr("app.adapters.metadata_providers.crossref.fetch_by_doi",
                        lambda s, doi: None)
    monkeypatch.setattr("app.adapters.metadata_providers.crossref.search_by_title",
                        lambda s, t, author=None, rows=3: [])
    monkeypatch.setattr("app.adapters.metadata_providers.openalex.search_by_title",
                        lambda s, t, rows=3: [])
    monkeypatch.setattr("app.adapters.metadata_providers.openalex.fetch_citation_count",
                        lambda s, doi: None)
    monkeypatch.setattr("app.adapters.metadata_providers.arxiv.fetch_by_id",
                        lambda s, arxiv_id: None)
    yield


@pytest.fixture(autouse=True)
def _clean_tables():
    """每个测试后清空全部表（保留 schema），保证测试相互独立。"""
    yield
    with engine.begin() as conn:
        conn.execute(text(
            "TRUNCATE paper_tag, paper_topic, paper_metadata, document_version, "
            "paper_file, paper, tag, research_topic, research_workspace, processing_job, "
            "parsed_document, paper_section, paper_chunk, app_setting "
            "RESTART IDENTITY CASCADE"
        ))


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def db_session():
    with SessionLocal() as session:
        yield session


# 供测试直接造数据
FactoriesTables = (Paper, PaperFile, DocumentVersion, PaperMetadata, Tag, ResearchTopic)


_PDF_CACHE: dict[str, bytes] = {}


def make_pdf_bytes(kind: str = "en_simple") -> bytes:
    """合成测试 PDF（无网络依赖）。kind: en_simple|en_two_col|zh|arxiv|no_text|corrupt

    同一 kind 返回相同字节（缓存）——PDF 内嵌创建时间会使每次生成字节不同，
    缓存保证"同一文件重复导入"的 sha256 去重测试是确定性的。
    """
    if kind in _PDF_CACHE:
        return _PDF_CACHE[kind]
    import pymupdf

    if kind == "corrupt":
        return b"this is not a pdf at all %PDF-fake garbage"

    doc = pymupdf.open()
    page = doc.new_page()  # A4

    if kind == "en_simple":
        page.insert_textbox(
            pymupdf.Rect(72, 72, 523, 160),
            "Deep Learning for Structure Prediction",
            fontsize=18, fontname="helv", align=0,
        )
        page.insert_textbox(
            pymupdf.Rect(72, 170, 523, 620),
            "Abstract. We study structure prediction with deep models.\n"
            "1. Introduction\nThis paper proposes a novel method.\n"
            "Contact: alice@example.com  DOI: 10.1000/test-doi-2024",
            fontsize=11, fontname="helv",
        )
    elif kind == "en_two_col":
        page.insert_textbox(
            pymupdf.Rect(72, 60, 523, 100),
            "A Two-Column Layout Paper  arXiv:1706.03762",
            fontsize=16, fontname="helv", align=1,
        )
        page.insert_textbox(
            pymupdf.Rect(57, 120, 283, 640),
            "1. Introduction Left column text. " * 12,
            fontsize=10, fontname="helv",
        )
        page.insert_textbox(
            pymupdf.Rect(312, 120, 538, 640),
            "2. Method Right column text. " * 12,
            fontsize=10, fontname="helv",
        )
    elif kind == "zh":
        try:
            pymupdf.Font("china-s")  # 探测内置简体中文字体是否可用
            fontname = "china-s"
        except Exception:  # 回退到系统字体
            page.insert_font(fontname="msyh", fontfile=r"C:\Windows\Fonts\msyh.ttc")
            fontname = "msyh"
        page.insert_textbox(
            pymupdf.Rect(60, 60, 535, 140), "基于深度学习的中文文献分析方法研究",
            fontsize=18, fontname=fontname, align=1,
        )
        page.insert_textbox(
            pymupdf.Rect(60, 160, 535, 500),
            "摘要：本文提出了一种面向中文学术论文的分析方法，讨论了元数据提取的难点。"
            "关键词：深度学习；中文文献；信息提取",
            fontsize=11, fontname=fontname,
        )
    elif kind == "arxiv":
        page.insert_textbox(
            pymupdf.Rect(72, 72, 523, 200),
            "Attention Is All You Need  arXiv:1706.03762v7",
            fontsize=16, fontname="helv",
        )
        page.insert_textbox(
            pymupdf.Rect(72, 210, 523, 400),
            "Abstract. The dominant sequence transduction models are based on "
            "recurrent networks. We propose the Transformer.",
            fontsize=11, fontname="helv",
        )
    elif kind == "en_sections":
        # 标准章节结构：供解析管线测试（quality 应为 high）
        page.insert_textbox(pymupdf.Rect(72, 50, 523, 90), "Synthetic Sections Paper",
                            fontsize=20, fontname="helv")
        page.insert_textbox(pymupdf.Rect(72, 100, 523, 130),
                            "Abstract", fontsize=13, fontname="helv")
        page.insert_textbox(pymupdf.Rect(72, 135, 523, 215),
                            "We study transformer quilting methods for delta retrieval. "
                            "Delta quilting improves retrieval quality across benchmarks. ",
                            fontsize=11, fontname="helv")
        page.insert_textbox(pymupdf.Rect(72, 230, 523, 260),
                            "1. Introduction", fontsize=13, fontname="helv")
        page.insert_textbox(pymupdf.Rect(72, 265, 523, 560),
                            "Quilting delta retrieval is central to modern systems. " * 16,
                            fontsize=11, fontname="helv")
        page.insert_textbox(pymupdf.Rect(72, 575, 523, 605),
                            "2. Method", fontsize=13, fontname="helv")
        page2 = doc.new_page()
        page2.insert_textbox(pymupdf.Rect(72, 60, 523, 330),
                             "Our method uses quilting attention over delta tables. " * 16,
                             fontsize=11, fontname="helv")
        page2.insert_textbox(pymupdf.Rect(72, 345, 523, 375), "References",
                             fontsize=13, fontname="helv")
        page2.insert_textbox(pymupdf.Rect(72, 380, 523, 560),
                             "[1] A. Author. Quilting delta tables. 2024.\n" * 8,
                             fontsize=11, fontname="helv")
    elif kind == "two_col_sections":
        page.insert_textbox(pymupdf.Rect(72, 50, 523, 90), "Two Column Sections",
                            fontsize=20, fontname="helv")
        page.insert_textbox(pymupdf.Rect(57, 110, 283, 400),
                            "1. Introduction\nLeft quilting column body text about delta. " * 8,
                            fontsize=10, fontname="helv")
        page.insert_textbox(pymupdf.Rect(312, 110, 538, 400),
                            "2. Method\nRight quilting column body text about delta. " * 8,
                            fontsize=10, fontname="helv")
    elif kind == "no_text":
        page.draw_rect(pymupdf.Rect(100, 100, 400, 400))  # 纯图形，无文本层
    else:
        raise ValueError(kind)

    data = doc.tobytes()
    doc.close()
    _PDF_CACHE[kind] = data
    return data


def fake_embed(texts: list[str], model: str | None = None) -> list[list[float]]:
    """确定性假向量：词哈希落桶。用于离线检索测试（相同词 → 相近向量）。"""
    import hashlib

    out = []
    for t in texts:
        vec = [0.0] * 1024
        for w in set(t.lower().split()):
            idx = int(hashlib.md5(w.encode()).hexdigest(), 16) % 1024
            vec[idx] += 1.0
        norm = sum(v * v for v in vec) ** 0.5 or 1.0
        out.append([v / norm for v in vec])
    return out
