"""标题启发式与标题匹配的离线测试（无网络、无数据库依赖）。"""

from __future__ import annotations

import pymupdf

from app.adapters.parsers.pymupdf_adapter import _line_text, extract_heuristic_title
from app.modules.metadata.service import _title_matches

TITLE_1 = "An Image is Worth 16x16 Words:"
TITLE_2 = "Transformers for Image Recognition at Scale"


def _make_pdf(
    tmp_path, *, rotated_stamp=False, horizontal_stamp=False, title_with_id=False
):
    doc = pymupdf.open()
    page = doc.new_page()
    stamp = "arXiv:2010.11929v2  [cs.CV]  3 Jun 2021"
    if rotated_stamp:
        page.insert_text((520, 220), stamp, fontsize=20, rotate=90)
    if horizontal_stamp:
        page.insert_text((72, 40), stamp, fontsize=20)
    first = TITLE_1 + ("  arXiv:2010.11929v2" if title_with_id else "")
    page.insert_text((72, 100), first, fontsize=17)
    page.insert_text((72, 125), TITLE_2, fontsize=17)
    page.insert_text((72, 180), "Abstract text about vision transformers.", fontsize=10)
    path = tmp_path / "paper.pdf"
    doc.save(path)
    doc.close()
    return str(path)


def test_ignores_rotated_arxiv_stamp(tmp_path):
    title = extract_heuristic_title(_make_pdf(tmp_path, rotated_stamp=True))
    assert title is not None
    assert title.startswith("An Image is Worth")
    assert "arXiv:" not in title


def test_ignores_horizontal_arxiv_stamp(tmp_path):
    title = extract_heuristic_title(_make_pdf(tmp_path, horizontal_stamp=True))
    assert title is not None
    assert title.startswith("An Image is Worth")
    assert "arXiv:" not in title


def test_strips_trailing_arxiv_id_from_title_line(tmp_path):
    title = extract_heuristic_title(_make_pdf(tmp_path, title_with_id=True))
    assert title is not None
    assert title.startswith("An Image is Worth")
    assert "arXiv:" not in title


def test_ligatures_are_normalized():
    assert (
        _line_text({"spans": [{"text": "Training data-efﬁcient"}]})
        == "Training data-efficient"
    )


def test_title_match_requires_exact_normalized_title():
    hint = "A Survey on Self-Supervised Representation Learning"
    assert _title_matches("A survey on self-supervised representation learning.", hint)
    assert not _title_matches(
        "Survey on Self-supervised Representation Learning Using Image Transformations",
        hint,
    )
    zh = "基于深度学习的中文文献分析方法研究"
    assert _title_matches(zh, zh)
