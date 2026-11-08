"""Docling 结构层管线（TECH-RESEARCH §1.3 第 1 层，MIT 许可）。

产出与 pymupdf_pipeline 相同形状的 dict（章节来自布局模型，带真实页码 provenance），
经 build_chunks 共享分块后可无缝接入同一套 ParsedDocument/Chunk/锚点体系。

注意：首次运行会从 HuggingFace 下载布局模型（国内网络设 HF_ENDPOINT=https://hf-mirror.com）；
CPU 推理每篇论文约 1-3 分钟，适合按需/后台执行。
"""
from __future__ import annotations

import re

from app.adapters.parsers.pymupdf_pipeline import Line, build_chunks, est_tokens

_KIND_MAP = {  # Docling section level → kind 猜测
    "references": "references", "bibliography": "references", "参考文献": "references",
    "abstract": "abstract", "摘要": "abstract",
}


def parse_document(path: str) -> dict:
    from docling.document_converter import DocumentConverter

    converter = DocumentConverter()
    result = converter.convert(path)
    doc = result.document

    all_lines: list[Line] = []
    sections: list = []  # 与 pymupdf_pipeline.ParsedSection 兼容的轻量对象
    cursor = 0

    class _Sec:
        def __init__(self, level, title, kind, page_start, char_start):
            self.level, self.title, self.kind = level, title, kind
            self.page_start, self.page_end = page_start, page_start
            self.char_start, self.char_end = char_start, char_start
            self.parent_index = None
            self.lines: list[Line] = []

    page_count = 0
    body_sizes: list[float] = []

    for item, _level in doc.iterate_items():
        prov = item.prov[0] if getattr(item, "prov", None) else None
        page_no = prov.page_no if prov else 1
        page_count = max(page_count, page_no or 1)
        label = str(getattr(item, "label", "") or "")
        text = ""
        if label in ("section_header", "title"):
            text = re.sub(r"\s+", " ", getattr(item, "text", "") or "").strip()
        elif label in ("text", "paragraph", "list_item", "caption", "footnote"):
            text = re.sub(r"\s+", " ", getattr(item, "text", "") or "").strip()
        elif label in ("table",):
            try:
                text = item.export_to_markdown(doc=doc)[:2000]  # type: ignore[attr-defined]
            except Exception:  # noqa: BLE001
                text = "[表格]"
        elif label in ("picture", "figure"):
            text = "[图]"
        if not text:
            continue

        line = Line(page=page_no or 1, text=text, char_start=cursor,
                    char_end=cursor + len(text), max_size=0.0, is_block_end=True)
        body_sizes.append(len(text))
        cursor = line.char_end + 1

        if label in ("section_header", "title"):
            # kind 由常见关键词猜（Docling 不给 kind）
            low = text.lower()
            kind = next((v for k, v in _KIND_MAP.items() if k in low), None)
            sections.append(_Sec(level=getattr(item, "level", None) or 1,
                                 title=text, kind=kind, page_start=line.page,
                                 char_start=line.char_start))
        elif sections:
            sections[-1].lines.append(line)
        else:
            # 章前内容挂一个伪章节（title 为空 → 归"前言区"处理）
            if not sections or sections[0].title != "前言区":
                sections.insert(0, _Sec(0, "前言区", None, line.page, line.char_start))
            sections[0].lines.append(line)

    # 闭合 char/page 区间
    for i, sec in enumerate(sections):
        nxt = sections[i + 1] if i + 1 < len(sections) else None
        sec.page_end = nxt.page_start if nxt else (all_lines[-1].page if all_lines else sec.page_start)
        sec.char_end = nxt.char_start if nxt else cursor
        if sec.lines:
            sec.page_end = max(sec.page_end, sec.lines[-1].page)

    chunks = build_chunks(
        [ln for s in sections for ln in s.lines],  # 仅用于 EOF 估计
        sections,
    )
    # 用真实行序重建 all_lines 供 build_chunks 的 pre 区判断
    all_lines = [ln for s in sections for ln in s.lines]

    has_refs = any(s.kind == "references" for s in sections)
    n_text_items = len(body_sizes)
    quality = "failed" if n_text_items < 5 else (
        "high" if len(sections) >= 4 and n_text_items > 60 else "low")
    stats = {
        "chars": cursor, "sections": len(sections), "chunks": len(chunks),
        "est_tokens": est_tokens(" ".join(ln.text for ln in all_lines)),
        "has_references": has_refs, "items": n_text_items,
    }
    return {
        "page_count": page_count,
        "sections": [
            {"level": s.level, "title": s.title, "kind": s.kind,
             "page_start": s.page_start, "page_end": s.page_end,
             "char_start": s.char_start, "char_end": s.char_end,
             "parent_index": s.parent_index}
            for s in sections
        ],
        "chunks": chunks,
        "stats": stats,
        "quality": quality,
    }
