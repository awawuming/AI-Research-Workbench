"""Crossref REST 提供方：DOI 精确查询 + query.bibliographic 标题查询。

- polite pool：User-Agent 带 mailto（base.make_client 已设）。
- 新政（2025-12 起）限流：单条 10 req/s、列表 3 req/s（polite），个人规模足够。
- query.title 已废弃，标题查询必须用 query.bibliographic。
"""
from __future__ import annotations

from app.adapters.metadata_providers.base import (
    ProviderError,
    ProviderResult,
    make_client,
    request_with_retry,
)

API = "https://api.crossref.org"


def fetch_by_doi(settings, doi: str) -> ProviderResult | None:
    """DOI 精确查询。404 返回 None（确证不存在），其他错误抛 ProviderError。"""
    with make_client(settings) as client:
        try:
            resp = request_with_retry(client, "GET", f"{API}/works/{doi}", settings=settings)
        except ProviderError as exc:
            if "404" in str(exc):
                return None
            raise
        item = resp.json()["message"]
        return ProviderResult(source="crossref", confidence="high", fields=_map(item))


def search_by_title(settings, title: str, *, author: str | None = None, rows: int = 3) -> list[ProviderResult]:
    """标题模糊查询：只按 relevance 返回候选，服务层负责校验。"""
    params: dict = {"query.bibliographic": title, "rows": rows}
    if author:
        params["query.author"] = author
    with make_client(settings) as client:
        resp = request_with_retry(
            client, "GET", f"{API}/works", settings=settings, params=params
        )
        items = resp.json()["message"].get("items", [])
        return [ProviderResult(source="crossref", confidence="medium", fields=_map(i)) for i in items]


def _map(item: dict) -> dict:
    fields: dict = {}
    titles = item.get("title") or []
    if titles:
        fields["title"] = titles[0]
    authors = [
        {"name": " ".join(x for x in (a.get("given"), a.get("family")) if x)}
        for a in item.get("author", [])
        if a.get("given") or a.get("family")
    ]
    # 组织作者（无 given/family）
    authors += [{"name": a["name"]} for a in item.get("author", []) if a.get("name")]
    if authors:
        fields["authors"] = authors
    date = item.get("issued", {}).get("date-parts", [[None]])
    if date and date[0] and date[0][0]:
        fields["year"] = int(date[0][0])
    if item.get("container-title"):
        fields["venue"] = item["container-title"][0]
        fields["venue_type"] = (
            "journal" if item.get("type") in ("journal-article", None) else item.get("type")
        )
    if item.get("volume"):
        fields["volume"] = str(item["volume"])
    if item.get("issue"):
        fields["issue"] = str(item["issue"])
    if item.get("page"):
        fields["pages"] = str(item["page"])
    if item.get("abstract"):
        fields["abstract"] = item["abstract"]
    if item.get("is-referenced-by-count") is not None:
        fields["citation_count"] = int(item["is-referenced-by-count"])
    return fields
