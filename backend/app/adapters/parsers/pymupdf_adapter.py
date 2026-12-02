"""PyMuPDF 适配器：P1 只用两件事——首页文本（元数据提取输入）与页数/文本层探测。

属于解析管线的"第 0 层"（TECH-RESEARCH §1.3）；完整解析在 P2 落地。
"""

from __future__ import annotations

import re

import pymupdf

_LIGATURES = str.maketrans(
    {
        "ﬀ": "ff",
        "ﬁ": "fi",
        "ﬂ": "fl",
        "ﬃ": "ffi",
        "ﬄ": "ffl",
        "ﬅ": "st",
        "ﬆ": "st",
    }
)

_BOILERPLATE = (
    re.compile(r"^arxiv:\s*\d{4}\.\d{4,5}", re.I),
    re.compile(r"^arxiv:\s*[a-z\-]+(?:\.[A-Z]{2})?/\d{7}", re.I),
    re.compile(r"^doi:\s*10\.", re.I),
    re.compile(r"^(?:https?://|www\.)", re.I),
    re.compile(r"^proceedings of\b", re.I),
    re.compile(r"^(?:preprint|under review|published as)\b", re.I),
    re.compile(r"^(?:page\s*)?\d+$", re.I),
    re.compile(r"^(?:©|copyright\b)", re.I),
)

_TRAILING_ID = re.compile(
    r"\s+(?:arxiv:\s*\d{4}\.\d{4,5}(?:v\d+)?|doi:\s*10\.\S+)\s*$", re.I
)


class PdfOpenError(Exception):
    """无法作为 PDF 打开（损坏/非 PDF/加密等）。"""


def probe(path: str) -> dict:
    """打开并探测基础信息。失败抛 PdfOpenError。"""
    try:
        doc = pymupdf.open(path)
    except Exception as exc:  # pymupdf 各类异常统一转译
        raise PdfOpenError(f"PDF 打开失败: {exc}") from exc
    try:
        if doc.needs_pass:
            raise PdfOpenError("PDF 已加密，暂不支持")
        page_count = doc.page_count
        has_text_layer = False
        for i in range(min(page_count, 2)):
            text = doc[i].get_text("text").strip()
            if len(text) >= 30:
                has_text_layer = True
                break
        return {"page_count": page_count, "has_text_layer": has_text_layer}
    finally:
        doc.close()


def extract_first_pages_text(path: str, max_pages: int = 2) -> str:
    """提取前 N 页文本，用于 DOI/arXiv ID 识别与语言探测。"""
    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        raise PdfOpenError(f"PDF 打开失败: {exc}") from exc
    try:
        parts = []
        for i in range(min(doc.page_count, max_pages)):
            parts.append(doc[i].get_text("text"))
        return "\n".join(parts)
    finally:
        doc.close()


def _line_text(line: dict) -> str:
    """按行重建文本：逐 span 直接拼接，保留 PDF 自带的空格。"""
    raw = "".join(span.get("text", "") for span in line.get("spans", []))
    raw = raw.translate(_LIGATURES)
    return re.sub(r"\s+", " ", raw).strip()


def extract_heuristic_title(path: str) -> str | None:
    """首页启发式标题：只取水平文本行，排除 arXiv/DOI/页码等样板，再取最大字号。

    arXiv 首页侧边的 ``arXiv:xxxx.xxxxx`` 印章常以 20pt 旋转插入，字号比标题还大；
    旧实现按 span 取最大字号会把印章当成标题。这里按行处理并过滤旋转文本与样板行。

    启发式，仍可能出错——结果只标记 source=heuristic，可被外部 API 结果覆盖。
    """
    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        raise PdfOpenError(f"PDF 打开失败: {exc}") from exc
    try:
        page = doc[0]
        page_height = page.rect.height
        lines: list[tuple[float, float, float, str]] = []
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                direction = line.get("dir", (1.0, 0.0))
                if abs(direction[0] - 1.0) > 1e-3 or abs(direction[1]) > 1e-3:
                    continue  # 跳过旋转/竖排文本（arXiv 侧边印章）
                spans = line.get("spans", [])
                text = _line_text(line)
                if not text or not spans:
                    continue
                bbox = line.get("bbox", (0.0, 0.0, 0.0, 0.0))
                if bbox[1] > page_height * 0.65:
                    continue  # 标题通常在首页上部
                if any(pattern.search(text) for pattern in _BOILERPLATE):
                    continue
                text = _TRAILING_ID.sub("", text).strip()
                if len(text) < 4:
                    continue
                size = max(span.get("size", 0.0) for span in spans)
                if size <= 0:
                    continue
                lines.append((size, bbox[1], bbox[0], text))
        if not lines:
            return None
        max_size = max(item[0] for item in lines)
        selected = sorted(
            (item for item in lines if item[0] >= max_size - 0.8),
            key=lambda item: (item[1], item[2]),
        )
        title = " ".join(item[3] for item in selected)
        title = re.sub(r"-\s+", "-", title)
        title = re.sub(r"\s+", " ", title).strip()
        if not (4 <= len(title) <= 400):
            return None
        return title
    finally:
        doc.close()
