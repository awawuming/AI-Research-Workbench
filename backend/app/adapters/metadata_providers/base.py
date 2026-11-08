"""元数据提供方基类与公共类型。

设计约束（TECH-RESEARCH §2.2）：
- 外部结果只是"补全建议"，带 source + confidence，合并策略在服务层。
- 所有网络调用必须带超时；失败抛 ProviderError，由服务层决定降级。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import httpx


class ProviderError(Exception):
    pass


@dataclass
class ProviderResult:
    """一次外部查询的标准化结果。fields 只包含命中的字段。"""

    source: str                    # crossref | openalex | arxiv
    confidence: str                # high | medium | low
    fields: dict = field(default_factory=dict)  # title/authors/year/venue/...
    extra: dict = field(default_factory=dict)   # provider 特有：arxiv categories 等


def make_client(settings) -> httpx.Client:
    headers = {
        "User-Agent": f"AI-Research-Workbench/0.1 (mailto:{settings.metadata_mailto})",
    }
    return httpx.Client(
        timeout=httpx.Timeout(settings.metadata_timeout_seconds),
        headers=headers,
        follow_redirects=True,
    )


def request_with_retry(client: httpx.Client, method: str, url: str, *, settings, **kwargs) -> httpx.Response:
    last_exc: Exception | None = None
    for attempt in range(1 + settings.metadata_max_retries):
        try:
            resp = client.request(method, url, **kwargs)
            resp.raise_for_status()
            return resp
        except Exception as exc:  # noqa: BLE001 - 统一转译
            last_exc = exc
    raise ProviderError(f"{url} 请求失败: {last_exc}")
