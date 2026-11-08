"""DOI / arXiv 标识符提取与归一（领域层，纯规则，无 IO）。"""
from __future__ import annotations

import re

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+)", re.IGNORECASE)
ARXIV_NEW_RE = re.compile(r"arxiv[:\s]*((\d{4})\.\d{4,5})(v\d+)?", re.IGNORECASE)
ARXIV_OLD_RE = re.compile(r"arxiv[:\s]*([a-z\-]+(?:\.[A-Z]{2})?/\d{7})", re.IGNORECASE)
ARXIV_URL_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/((?:\d{4}\.\d{4,5})(?:v\d+)?|[a-z\-]+(?:\.[A-Z]{2})?/\d{7})", re.IGNORECASE)
DOI_URL_RE = re.compile(r"(?:doi\.org|dx\.doi\.org)/(10\.\d{4,9}/[^\s\"<>]+)", re.IGNORECASE)

_TRAIL = ".,;:)]}>'\""


def _clean_doi(raw: str) -> str:
    doi = raw.strip().rstrip(_TRAIL)
    return doi.lower()  # DOI 不区分大小写，统一小写存储


def normalize_arxiv(raw: str) -> str:
    """归一为无版本号的规范形式：2401.12345 或 cs/0501001。"""
    arxiv_id = raw.strip()
    arxiv_id = re.sub(r"v\d+$", "", arxiv_id, flags=re.IGNORECASE)
    return arxiv_id.lower()


def extract_identifiers(text: str) -> dict:
    """从文本（如 PDF 首页）提取标识符。返回 {doi, arxiv_id}（可空）。"""
    result = {"doi": None, "arxiv_id": None}
    if not text:
        return result

    m = DOI_URL_RE.search(text)
    if m:
        result["doi"] = _clean_doi(m.group(1))
    if result["doi"] is None:
        m = DOI_RE.search(text)
        if m:
            candidate = _clean_doi(m.group(1))
            # 粗筛：明显不是 DOI 的误报（如 DOI 后跟大量正文）
            if len(candidate) <= 120 and " " not in candidate.split("/")[1][:40]:
                result["doi"] = candidate

    m = ARXIV_URL_RE.search(text) or ARXIV_NEW_RE.search(text) or ARXIV_OLD_RE.search(text)
    if m:
        result["arxiv_id"] = normalize_arxiv(m.group(1))
    return result


def parse_identifier_input(raw: str) -> dict:
    """解析用户输入（DOI / arXiv ID / arxiv.org 或 doi.org 链接）。失败抛 ValueError。"""
    s = raw.strip()
    ids = extract_identifiers(s)
    if ids["arxiv_id"]:
        return {"arxiv_id": ids["arxiv_id"], "doi": None}
    if ids["doi"]:
        return {"doi": ids["doi"], "arxiv_id": None}
    # 直接输入裸 arXiv ID（如 1706.03762）
    if re.fullmatch(r"\d{4}\.\d{4,5}(v\d+)?", s):
        return {"arxiv_id": normalize_arxiv(s), "doi": None}
    if re.fullmatch(r"[a-z\-]+(?:\.[A-Z]{2})?/\d{7}", s, re.IGNORECASE):
        return {"arxiv_id": normalize_arxiv(s), "doi": None}
    # 直接输入裸 DOI
    m = DOI_RE.fullmatch(s.rstrip(_TRAIL))
    if m:
        return {"doi": _clean_doi(m.group(1)), "arxiv_id": None}
    raise ValueError("无法识别的标识符：请输入 DOI、arXiv ID 或对应链接")
