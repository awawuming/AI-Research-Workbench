"""元数据提供方的离线单元测试。"""

from __future__ import annotations

from app.adapters.metadata_providers import openalex


class _FakeResponse:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


class _FakeClient:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _patch(monkeypatch, payload):
    captured = {}

    def fake_request(client, method, url, *, settings, **kwargs):
        captured.update(kwargs)
        return _FakeResponse(payload)

    monkeypatch.setattr(openalex, "make_client", lambda settings: _FakeClient())
    monkeypatch.setattr(openalex, "request_with_retry", fake_request)
    return captured


def test_citation_count_rejects_mismatched_doi(monkeypatch):
    captured = _patch(
        monkeypatch,
        {
            "doi": "https://doi.org/10.18653/v1/2024.findings-naacl.130",
            "cited_by_count": 99,
        },
    )
    # OpenAlex 对 arXiv DOI 的解析曾落到这篇 NAACL 论文上
    assert openalex.fetch_citation_count(object(), "10.48550/arXiv.2308.11483") is None
    assert "mailto" not in captured  # httpx.Client.request 不接受 mailto 关键字


def test_citation_count_accepts_matching_doi(monkeypatch):
    _patch(
        monkeypatch,
        {"doi": "https://doi.org/10.1038/nature14539", "cited_by_count": 42},
    )
    assert openalex.fetch_citation_count(object(), "10.1038/nature14539") == 42


def test_normalized_doi_handles_url_prefixes():
    assert (
        openalex._normalized_doi("https://doi.org/10.1038/NATURE14539")
        == "10.1038/nature14539"
    )
    assert openalex._normalized_doi("10.1038/nature14539") == "10.1038/nature14539"
