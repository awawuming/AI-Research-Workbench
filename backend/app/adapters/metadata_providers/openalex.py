"""OpenAlex 提供方：标题检索（无 DOI 时的降级链第一站）+ 引用数补全。

- 免费无 key；polite pool 走 User-Agent mailto；免费额度 100k credits/天。
- 检索命中须由服务层校验作者/年份后才可采纳。
"""

from __future__ import annotations

from app.adapters.metadata_providers.base import (
    ProviderResult,
    make_client,
    request_with_retry,
)

API = "https://api.openalex.org"


def search_by_title(settings, title: str, *, rows: int = 3) -> list[ProviderResult]:
    params = {"search": title, "per-page": rows, "mailto": settings.metadata_mailto}
    with make_client(settings) as client:
        resp = request_with_retry(
            client, "GET", f"{API}/works", settings=settings, params=params
        )
        items = resp.json().get("results", [])
        return [
            ProviderResult(source="openalex", confidence="medium", fields=_map(w))
            for w in items
        ]


def _normalized_doi(value: str | None) -> str:
    value = (value or "").strip().lower()
    for prefix in (
        "https://doi.org/",
        "http://doi.org/",
        "https://dx.doi.org/",
        "http://dx.doi.org/",
    ):
        if value.startswith(prefix):
            return value[len(prefix) :]
    return value


def fetch_citation_count(settings, doi: str) -> int | None:
    """按 DOI 取引用数（引用数统一走 OpenAlex，TECH-RESEARCH §2.2）。

    OpenAlex 对 10.48550/arXiv.* 的解析可能落到不相关记录；返回记录的 DOI
    必须与请求一致，否则宁可返回 None，也不把别人的引用数写进本论文。
    """
    with make_client(settings) as client:
        try:
            resp = request_with_retry(
                client, "GET", f"{API}/works/doi:{doi}", settings=settings
            )
        except Exception:
            return None
        data = resp.json()
        returned = data.get("doi")
        if not returned or _normalized_doi(returned) != _normalized_doi(doi):
            return None
        count = data.get("cited_by_count")
        return int(count) if count is not None else None


def _map(work: dict) -> dict:
    fields: dict = {}
    if work.get("display_name"):
        fields["title"] = work["display_name"]
    authors = [
        {"name": a["author"]["display_name"]}
        for a in work.get("authorships", [])
        if a.get("author", {}).get("display_name")
    ]
    if authors:
        fields["authors"] = authors
    if work.get("publication_year"):
        fields["year"] = int(work["publication_year"])
    loc = work.get("primary_location") or {}
    source = loc.get("source") or {}
    if source.get("display_name"):
        fields["venue"] = source["display_name"]
        fields["venue_type"] = source.get("type")  # journal | conference | repository
    if work.get("type"):
        fields.setdefault(
            "venue_type", "preprint" if work["type"] == "preprint" else None
        )
    if work.get("cited_by_count") is not None:
        fields["citation_count"] = int(work["cited_by_count"])
    abstract_inv = work.get("abstract_inverted_index")
    if abstract_inv:
        # 倒排索引还原摘要
        positions: dict[int, str] = {}
        for word, idxs in abstract_inv.items():
            for i in idxs:
                positions[i] = word
        fields["abstract"] = " ".join(positions[i] for i in sorted(positions))
    return fields
