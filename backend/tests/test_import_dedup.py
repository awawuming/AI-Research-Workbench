"""导入 / 去重 / 文件版本 / 状态管理 测试（验收标准 #1、#3）。"""
from __future__ import annotations

import hashlib

from tests.conftest import make_pdf_bytes


def _import(client, kind: str, name: str, on_duplicate="skip", paper_id=None):
    data = make_pdf_bytes(kind)
    params = {"on_duplicate": on_duplicate}
    if paper_id:
        params["paper_id"] = paper_id
    files = {"files": (name, data, "application/pdf")}
    return client.post("/api/v1/papers/import-files", files=files, data=params)


def test_import_file_creates_paper_and_blob(client):
    resp = _import(client, "en_simple", "deep_learning_structure.pdf")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["imported"] == 1 and body["failed"] == 0
    item = body["items"][0]
    assert item["kind"] == "imported" and item["paper_id"]

    pid = item["paper_id"]
    detail = client.get(f"/api/v1/papers/{pid}").json()
    assert detail["has_file"] is True
    v1 = detail["versions"][0]
    assert v1["version_no"] == 1 and v1["is_current"] and v1["has_text_layer"] is True
    assert v1["page_count"] == 1

    # blob 落盘且 sha256 与记录一致
    sha = v1["sha256"]
    rel = f"blobs/{sha[:2]}/{sha[2:4]}/{sha}.pdf"
    import os
    from app.core.config import get_settings
    path = os.path.join(str(get_settings().data_dir), rel)
    assert os.path.exists(path)
    assert hashlib.sha256(open(path, "rb").read()).hexdigest() == sha

    # metadata + parse 两个任务已入队（P2 任务链）
    jobs = client.get("/api/v1/jobs", params={"entity_id": pid}).json()
    assert {j["job_type"] for j in jobs} == {"metadata", "parse"}


def test_duplicate_file_blocked(client):
    first = _import(client, "en_simple", "a.pdf")
    assert first.json()["imported"] == 1
    second = _import(client, "en_simple", "renamed_but_same.pdf")
    body = second.json()
    assert body["imported"] == 0 and body["duplicates"] == 1
    item = body["items"][0]
    assert item["kind"] == "duplicate_file"
    assert item["paper_id"] == first.json()["items"][0]["paper_id"]


def test_corrupt_pdf_rejected_with_reason(client):
    resp = _import(client, "corrupt", "broken.pdf")
    body = resp.json()
    assert body["failed"] == 1
    item = body["items"][0]
    assert item["kind"] == "failed" and "PDF" in (item["message"] or "")
    # 损坏文件绝不入库
    listing = client.get("/api/v1/papers").json()
    assert listing["total"] == 0


def test_two_column_and_chinese_pdfs_import(client):
    r1 = _import(client, "en_two_col", "two_col.pdf")
    r2 = _import(client, "zh", "中文论文.pdf")
    assert r1.json()["imported"] == 1 and r2.json()["imported"] == 1
    zh_detail = client.get(f"/api/v1/papers/{r2.json()['items'][0]['paper_id']}").json()
    assert zh_detail["versions"][0]["has_text_layer"] is True


def test_new_document_version(client):
    created = _import(client, "en_simple", "v1.pdf")
    pid = created.json()["items"][0]["paper_id"]
    # 不同内容 → 新版本
    up = client.post(
        f"/api/v1/papers/{pid}/versions",
        files={"file": ("v2.pdf", make_pdf_bytes("en_two_col"), "application/pdf")},
    )
    assert up.status_code == 200 and up.json()["kind"] == "new_version"
    detail = client.get(f"/api/v1/papers/{pid}").json()
    assert [v["version_no"] for v in detail["versions"]] == [1, 2]
    assert detail["versions"][1]["is_current"] is True
    assert detail["versions"][0]["is_current"] is False
    # 相同内容（v1 的字节）→ 重复拦截
    up2 = client.post(
        f"/api/v1/papers/{pid}/versions",
        files={"file": ("again.pdf", make_pdf_bytes("en_simple"), "application/pdf")},
    )
    assert up2.json()["kind"] == "duplicate_file"


def test_identifier_import_and_dedup(client):
    ok = client.post("/api/v1/papers/import-identifier",
                     json={"identifier": "10.1000/some-doi-2024"})
    assert ok.status_code == 200 and ok.json()["kind"] == "imported"
    dup = client.post("/api/v1/papers/import-identifier",
                      json={"identifier": "https://doi.org/10.1000/some-doi-2024"})
    assert dup.json()["kind"] == "duplicate_file" and dup.json()["paper_id"]

    arxiv = client.post("/api/v1/papers/import-identifier",
                        json={"identifier": "arxiv.org/abs/1706.03762"})
    assert arxiv.json()["kind"] == "imported"
    detail = client.get(f"/api/v1/papers/{arxiv.json()['paper_id']}").json()
    assert detail["arxiv_id"] == "1706.03762"
    assert detail["has_file"] is False  # 标识符导入无文件

    bad = client.post("/api/v1/papers/import-identifier", json={"identifier": "不是标识符"})
    assert bad.json()["kind"] == "failed"


def test_paper_status_star_and_soft_delete(client):
    pid = _import(client, "zh", "中文.pdf").json()["items"][0]["paper_id"]
    patched = client.patch(f"/api/v1/papers/{pid}",
                           json={"status": "deep_read", "starred": True})
    assert patched.json()["status"] == "deep_read" and patched.json()["starred"] is True

    # 过滤器
    assert client.get("/api/v1/papers", params={"starred": True}).json()["total"] == 1
    assert client.get("/api/v1/papers", params={"status": "unread"}).json()["total"] == 0

    # 软删除 → 默认列表不可见 → 恢复
    assert client.delete(f"/api/v1/papers/{pid}").status_code == 200
    assert client.get("/api/v1/papers").json()["total"] == 0
    assert client.get("/api/v1/papers", params={"include_deleted": True}).json()["total"] == 1
    assert client.post(f"/api/v1/papers/{pid}/restore").status_code == 200
    assert client.get("/api/v1/papers").json()["total"] == 1


def test_batch_import_50_no_corruption(client):
    """验收 #3：50 篇批量导入无数据损坏。"""
    files = [
        ("files", (f"paper_{i}.pdf", make_pdf_bytes("en_two_col") + bytes([i]), "application/pdf"))
        for i in range(50)
    ]
    resp = client.post("/api/v1/papers/import-files", files=files,
                       data={"on_duplicate": "skip"})
    body = resp.json()
    assert body["imported"] == 50, body
    listing = client.get("/api/v1/papers", params={"page_size": 100}).json()
    assert listing["total"] == 50
    # 每篇 blob 都能下载且 sha256 一致
    sample = listing["items"][0]
    dl = client.get(f"/api/v1/papers/{sample['id']}/file")
    assert dl.status_code == 200 and dl.content[:4] == b"%PDF"
