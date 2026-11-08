"""arXiv API 提供方：按 ID 查询（Atom XML，手写轻量解析避免引入额外依赖）。

- 官方建议请求间隔 3s；单用户单篇导入频率远低于此，仅在批量时串行自然间隔。
- arXiv 无引用数据（引用数走 OpenAlex）。
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from app.adapters.metadata_providers.base import ProviderResult, make_client, request_with_retry

API = "https://export.arxiv.org/api/query"
_NS = {"a": "http://www.w3.org/2005/Atom", "ax": "http://arxiv.org/schemas/atom"}


def fetch_by_id(settings, arxiv_id: str) -> ProviderResult | None:
    with make_client(settings) as client:
        resp = request_with_retry(
            client, "GET", API, settings=settings, params={"id_list": arxiv_id, "max_results": 1}
        )
    root = ET.fromstring(resp.text)
    entries = root.findall("a:entry", _NS)
    if not entries:
        return None
    entry = entries[0]
    # arXiv 对未知 ID 也返回带标题为 "Error" 的空 entry
    title = re.sub(r"\s+", " ", entry.findtext("a:title", default="", namespaces=_NS)).strip()
    if not title or title.lower() == "error":
        return None
    authors = [
        {"name": re.sub(r"\s+", " ", a.findtext("a:name", default="", namespaces=_NS)).strip()}
        for a in entry.findall("a:author", _NS)
    ]
    authors = [a for a in authors if a["name"]]
    fields: dict = {"title": title}
    if authors:
        fields["authors"] = authors
    published = entry.findtext("a:published", default=None, namespaces=_NS)
    if published:
        fields["year"] = int(published[:4])
    summary = re.sub(r"\s+", " ", entry.findtext("a:summary", default="", namespaces=_NS)).strip()
    if summary:
        fields["abstract"] = summary
    cats = [c.get("term") for c in entry.findall("a:category", _NS) if c.get("term")]
    primary_el = entry.find("ax:primary_category", _NS)
    primary = (primary_el.get("term") if primary_el is not None else None) or (
        cats[0] if cats else None
    )
    extra = {"categories": cats, "primary_category": primary}
    return ProviderResult(source="arxiv", confidence="high", fields=fields, extra=extra)
