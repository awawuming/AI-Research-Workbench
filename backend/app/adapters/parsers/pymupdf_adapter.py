"""PyMuPDF 适配器：P1 只用两件事——首页文本（元数据提取输入）与页数/文本层探测。

属于解析管线的"第 0 层"（TECH-RESEARCH §1.3）；完整解析在 P2 落地。
"""
from __future__ import annotations

import pymupdf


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


def extract_heuristic_title(path: str) -> str | None:
    """首页启发式标题：取最大字号的连续文本行（第一页顶部区域）。

    启发式，会出错——因此结果只标记 source=heuristic，可被外部 API 高置信结果覆盖。
    """
    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        raise PdfOpenError(f"PDF 打开失败: {exc}") from exc
    try:
        page = doc[0]
        spans: list[dict] = []
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    txt = span["text"].strip()
                    if txt:
                        spans.append({"text": txt, "size": span["size"], "y": span["bbox"][1]})
        if not spans:
            return None
        # 过滤页码/极短行，取最大字号
        candidates = [s for s in spans if len(s["text"]) >= 4]
        if not candidates:
            return None
        max_size = max(s["size"] for s in candidates)
        # 同字号、按 y 排序拼接（多行大标题）
        lines = sorted(
            (s for s in candidates if s["size"] >= max_size - 0.6), key=lambda s: s["y"]
        )
        title = " ".join(s["text"] for s in lines).strip()
        if not (4 <= len(title) <= 400):
            return None
        return title
    finally:
        doc.close()
