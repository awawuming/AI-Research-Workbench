"""工作区（Topic/标签）+ 任务 API + 导出 测试。"""
from __future__ import annotations

from tests.conftest import make_pdf_bytes
from tests.test_metadata_merge import _mk_paper  # 复用导入助手


def test_topic_crud_and_membership(client):
    t = client.post("/api/v1/topics", json={"name": "实时换脸", "color": "#409EFF"})
    assert t.status_code == 200
    tid = t.json()["id"]
    # 重名冲突
    assert client.post("/api/v1/topics", json={"name": "实时换脸"}).status_code == 409

    pids = [_mk_paper(client, None, "en_two_col", variant=i + 1) for i in range(2)]
    r = client.post(f"/api/v1/topics/{tid}/papers", json={"paper_ids": pids})
    assert r.json()["added"] == 2

    # 按 topic 过滤
    listing = client.get("/api/v1/papers", params={"topic_id": tid}).json()
    assert listing["total"] == 2

    detail = client.get(f"/api/v1/papers/{pids[0]}").json()
    assert [x["name"] for x in detail["topics"]] == ["实时换脸"]

    # 移除 + 改名 + 删除（论文不动）
    client.delete(f"/api/v1/topics/{tid}/papers/{pids[0]}")
    assert client.get("/api/v1/papers", params={"topic_id": tid}).json()["total"] == 1
    client.patch(f"/api/v1/topics/{tid}", json={"name": "换脸研究"})
    client.delete(f"/api/v1/topics/{tid}")
    assert client.get("/api/v1/topics").json() == []
    assert client.get("/api/v1/papers").json()["total"] == 2


def test_tags_flow(client):
    p = _mk_paper(client, None, "zh")
    r = client.post(f"/api/v1/papers/{p}/tags", json={"names": ["NLP", "中文", "NLP"]})
    names = sorted(t["name"] for t in r.json()["tags"])
    assert names == ["NLP", "中文"]  # 去重
    # 按标签过滤
    tag_id = r.json()["tags"][0]["id"]
    assert client.get("/api/v1/papers", params={"tag_id": tag_id}).json()["total"] == 1
    # 摘除
    client.delete(f"/api/v1/papers/{p}/tags/{tag_id}")
    assert client.get("/api/v1/papers", params={"tag_id": tag_id}).json()["total"] == 0
    # 删除标签
    assert client.delete(f"/api/v1/tags/{tag_id}").status_code == 200


def test_job_listing_and_retry_validation(client, db_session):
    p = _mk_paper(client, None, "en_simple")  # 导入自动入队 metadata 任务
    jobs = client.get("/api/v1/jobs", params={"entity_id": p}).json()
    assert jobs and jobs[0]["status"] == "queued"
    # 未运行的任务不可重试
    r = client.post(f"/api/v1/jobs/{jobs[0]['id']}/retry")
    assert r.status_code == 422


def test_export_csv_json(client):
    p = _mk_paper(client, None, "zh")
    client.patch(f"/api/v1/papers/{p}", json={"starred": True})

    csv_resp = client.get("/api/v1/export/papers.csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    text = csv_resp.content.decode("utf-8-sig")
    assert "id,title" in text  # 未跑元数据任务 → 文件名主干占位标题
    assert text.splitlines()[1].startswith(f"{p},")

    json_resp = client.get("/api/v1/export/papers.json")
    items = json_resp.json()
    assert len(items) == 1 and items[0]["id"] == p
    assert items[0]["tags"] == []
