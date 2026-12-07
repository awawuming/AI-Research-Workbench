"""PyMuPDF 快速解析管线（TECH-RESEARCH §1.3 第 0 层）。

产出（全部带页码锚点，供证据定位）：
- 按阅读顺序的全文（单栏直排；双栏检测后按 左列→右列 重排）
- 章节树（编号/关键词/字号三种启发式，inferred=True，可被人工修正或结构层覆盖）
- 分块（300–500 token 目标，标题面包屑，不跨章节；page/char 锚点）

已知局限（P2 实测待改进）：跨栏段落拼装、复杂公式/表格区域——质量评级会标 low，
后续由 Docling/MinerU 结构层替代（新 ParsedDocument 版本，锚点体系不变）。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import pymupdf

# ---- 章节关键词 → (level, kind) ----
_KEYWORDS: dict[str, tuple[int, str]] = {
    "abstract": (1, "abstract"), "summary": (1, "abstract"), "摘要": (1, "abstract"),
    "introduction": (1, "introduction"), "引言": (1, "introduction"), "绪论": (1, "introduction"),
    "related work": (1, "related"), "background": (1, "related"), "相关工作": (1, "related"),
    "method": (1, "methods"), "methods": (1, "methods"), "methodology": (1, "methods"),
    "approach": (1, "methods"), "model": (1, "methods"), "方法": (1, "methods"),
    "experiments": (1, "experiments"), "experiment": (1, "experiments"),
    "evaluation": (1, "experiments"), "实验": (1, "experiments"),
    "results": (1, "results"), "结果": (1, "results"),
    "discussion": (1, "discussion"), "讨论": (1, "discussion"),
    "conclusion": (1, "conclusion"), "conclusions": (1, "conclusion"), "结论": (1, "conclusion"),
    "references": (1, "references"), "bibliography": (1, "references"), "参考文献": (1, "references"),
    "acknowledgment": (1, "acknowledgment"), "acknowledgment s": (1, "acknowledgment"),
    "acknowledgement": (1, "acknowledgment"), "致谢": (1, "acknowledgment"),
    "appendix": (1, "appendix"), "附录": (1, "appendix"),
}

_NUMBERED = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})[.．]?\s+(\S.{0,120})$")
_NOISE = re.compile(r"^[\s\d\.\-—–|·•]+$")  # 页码/分隔线等


def est_tokens(text: str) -> int:
    """粗略 token 估计（bge-m3 XLM-R 量级：英文 ~1.3/词，中文 ~1.6/字）。"""
    en = len(re.findall(r"[A-Za-z0-9]+", text))
    zh = len(re.findall(r"[\u4e00-\u9fff]", text))
    return int(en * 1.3 + zh * 1.6)


@dataclass
class Line:
    page: int          # 1-based
    text: str
    char_start: int    # 全文线性偏移
    char_end: int
    max_size: float    # 行内最大字号
    is_block_end: bool  # 所在文本块结束（段落边界）


def build_chunks(all_lines: list[Line], sections: list["ParsedSection"]) -> list[dict]:
    """共享分块器（PyMuPDF/Docling 两管线通用）：不跨章节、标题面包屑、token 上限。"""
    chunks: list[dict] = []
    idx = 0

    def flush(lines: list[Line], breadcrumb: str) -> None:
        nonlocal idx
        if not lines:
            return
        buf: list[Line] = []
        tok = 0

        def emit() -> None:
            nonlocal buf, tok, idx
            if not buf:
                return
            text = "\n".join(x.text for x in buf)
            chunks.append({
                "chunk_index": idx, "breadcrumb": breadcrumb, "text": text,
                "token_count": est_tokens(text),
                "page_start": buf[0].page, "page_end": buf[-1].page,
                "char_start": buf[0].char_start, "char_end": buf[-1].char_end,
            })
            idx += 1
            buf, tok = [], 0

        for ln in lines:
            buf.append(ln)
            tok += est_tokens(ln.text) + 1
            if (tok >= 320 and ln.is_block_end) or tok >= 640:
                emit()
        emit()

    pre_end = sections[0].char_start if sections else 0
    flush([ln for ln in all_lines if ln.char_end <= pre_end], "前言区")
    for sec in sections:
        flush(sec.lines, sec.title)
    return chunks


@dataclass
class ParsedSection:
    level: int
    title: str
    kind: str | None
    page_start: int
    char_start: int
    page_end: int = 0
    char_end: int = 0
    parent_index: int | None = None
    lines: list[Line] = field(default_factory=list)


def _detect_two_column(page: pymupdf.Page) -> bool:
    """简单双栏检测：文本块明显聚在左右两半且都成规模。"""
    blocks = [b for b in page.get_text("blocks") if b[6] == 0]
    if len(blocks) < 6:
        return False
    # Text bounds are unrotated; Page.rect swaps axes at 90/270 degrees.
    w = page.cropbox.width
    left = [b for b in blocks if b[2] <= w * 0.58]
    right = [b for b in blocks if b[0] >= w * 0.42]
    cross = len(blocks) - len(left) - len(right)
    return len(left) >= 3 and len(right) >= 3 and cross <= len(blocks) * 0.25


def _ordered_blocks(page: pymupdf.Page) -> list[tuple]:
    """单栏：按 (y,x)；双栏：左列 (y,x) → 右列 (y,x)。"""
    blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
    if _detect_two_column(page):
        w = page.cropbox.width
        left = sorted((b for b in blocks if b[2] <= w * 0.58), key=lambda b: (b[1], b[0]))
        right = sorted((b for b in blocks if b[2] > w * 0.58), key=lambda b: (b[1], b[0]))
        return left + right
    return sorted(blocks, key=lambda b: (round(b[1] / 4), b[0]))


def _iter_lines(page: pymupdf.Page, page_no: int) -> list[Line]:
    """把一页的有序块展开成行（带全局字符偏移在调用方拼接时维护）。"""
    out: list[Line] = []
    blocks = _ordered_blocks(page)
    for bi, b in enumerate(blocks):
        block_text = b[4].rstrip("\n")
        lines = block_text.splitlines()
        # 块内最大字号（标题判定用）
        max_size = 0.0
        for bl in page.get_text("dict", clip=pymupdf.Rect(*b[:4]))["blocks"]:
            for ln in bl.get("lines", []):
                for sp in ln.get("spans", []):
                    max_size = max(max_size, sp["size"])
        for li, t in enumerate(lines):
            t = t.rstrip()
            if not t:
                continue
            out.append(Line(page=page_no, text=t, char_start=0, char_end=0,
                            max_size=max_size, is_block_end=(li == len(lines) - 1 and bi == len(blocks) - 1)))
    return out


_NOISE_PATTERNS = re.compile(
    r"arxiv:\d{4}\.\d{4,5}|doi:|https?://|@|^\d+ [A-Z][a-z]+ [a-z]"  # arXiv 戳/链接/邮箱/图注
)


def _heading_of(line: Line, body_size: float, title_zone: set[int]) -> tuple[int, str, str] | None:
    """返回 (level, title, kind) 或 None。三种启发式：编号 > 关键词 > 字号。"""
    t = line.text.strip()
    if not t or len(t) > 130 or _NOISE.match(t):
        return None
    # 明确的非标题噪声：arXiv 侧戳/URL/邮箱/以句号结尾的句子（图注）
    if t.endswith((".", "。", ";", "，", ",", ":", "；")) and not t.lower().endswith("abstract"):
        return None
    if _NOISE_PATTERNS.search(t.lower()):
        return None
    m = _NUMBERED.match(t)
    if m:
        rest = m.group(2).strip()
        if rest.endswith(".") or len(rest.split()) > 10:
            return None  # 图注 / 长句
        first = m.group(1).split(".")[0]
        if not first.isdigit() or int(first) < 1:
            return None  # "0.3 F1 behind..." 之类正文小数
        if line.max_size < body_size * 0.9:
            return None  # 标题不应比正文小
        dots = m.group(1).count(".")
        return (min(dots + 1, 4), f"{m.group(1)} {rest}", "numbered")
    low = re.sub(r"[^a-z\u4e00-\u9fff ]", "", t.lower()).strip()
    if low in _KEYWORDS and len(t) < 40:
        lv, kind = _KEYWORDS[low]
        return (lv, t, kind)
    # 字号启发式：显著大于正文、短、不在第 1 页标题/作者区
    if (body_size > 0 and line.char_start not in title_zone
            and line.max_size >= body_size * 1.18 and line.max_size < body_size * 2.0
            and 4 <= len(t) <= 60 and len(t.split()) <= 10
            and not re.search(r"\d+x\d+|^\d+[\d\s\.x×%]+$", t)):  # 图形里的卷积标签
        return (1, t, "font")
    return None


def parse_document(path: str) -> dict:
    doc = pymupdf.open(path)
    try:
        if doc.needs_pass:
            raise ValueError("PDF 已加密")
        all_lines: list[Line] = []
        page_bounds: list[tuple[int, int, int]] = []  # (page, char_start, char_end)
        cursor = 0
        page_count = doc.page_count
        for pno in range(page_count):
            lines = _iter_lines(doc[pno], pno + 1)
            start = cursor
            for ln in lines:
                ln.char_start = cursor
                ln.char_end = cursor + len(ln.text)
                cursor = ln.char_end + 1  # 换行符
            page_bounds.append((pno + 1, start, cursor))
            all_lines.extend(lines)

        total_chars = cursor

        # 正文字号 = 行数加权中位数字号
        sizes = sorted(ln.max_size for ln in all_lines if ln.text)
        body_size = sizes[len(sizes) // 2] if sizes else 0.0
        # 第 1 页标题区（标题/作者/副标题）：字号 ≥ 0.9×第1页最大字号的行，不参与标题启发式
        p1 = [ln for ln in all_lines if ln.page == 1]
        title_zone: set[int] = set()
        if p1:
            p1_max = max(x.max_size for x in p1)
            if p1_max >= body_size * 1.3:
                title_zone = {x.char_start for x in p1 if x.max_size >= p1_max * 0.9}

        # ---- 章节检测 ----
        sections: list[ParsedSection] = []
        stack: list[ParsedSection] = []
        for ln in all_lines:
            h = _heading_of(ln, body_size, title_zone)
            if h is None:
                if stack:
                    stack[-1].lines.append(ln)
                continue
            level, title, kind = h
            sec = ParsedSection(level=level, title=title, kind=kind if kind != "numbered" else None,
                                page_start=ln.page, char_start=ln.char_start)
            while stack and stack[-1].level >= level:
                stack.pop()
            sec.parent_index = next(
                (i for i, s in enumerate(sections) if s is stack[-1]), None
            ) if stack else None
            sections.append(sec)
            stack.append(sec)

        for i, sec in enumerate(sections):
            nxt = sections[i + 1] if i + 1 < len(sections) else None
            sec.page_end = (nxt.page_start if nxt else all_lines[-1].page) if all_lines else sec.page_start
            sec.char_end = nxt.char_start if nxt else cursor
            # 补收上一节结尾到本节标题之间的行（归属错误容忍：行只归一节）
        # 重新按 char 区间归属行（标题行之间的行归前一个标题）
        for sec in sections:
            sec.lines = []
        cur = None
        si = 0
        for ln in all_lines:
            while si < len(sections) and ln.char_start >= sections[si].char_start:
                cur = sections[si]
                si += 1
            if cur is not None:
                cur.lines.append(ln)

        # ---- 分块（不跨章节；章前内容归"序"块） ----
        chunks = build_chunks(all_lines, sections)

        has_refs = any(s.kind in ("references",) for s in sections)
        quality = "failed" if total_chars < 200 else (
            "high" if len(sections) >= 4 and total_chars > 2000 else "low")
        stats = {
            "chars": total_chars, "lines": len(all_lines), "sections": len(sections),
            "chunks": len(chunks), "body_font_size": round(body_size, 1),
            "est_tokens": est_tokens("".join(ln.text for ln in all_lines)),
            "has_references": has_refs,
        }
        return {
            "page_count": page_count,
            "sections": [
                {
                    "level": s.level, "title": s.title, "kind": s.kind,
                    "page_start": s.page_start, "page_end": s.page_end,
                    "char_start": s.char_start, "char_end": s.char_end,
                    "parent_index": s.parent_index,
                }
                for s in sections
            ],
            "chunks": chunks,
            "stats": stats,
            "quality": quality,
        }
    finally:
        doc.close()
