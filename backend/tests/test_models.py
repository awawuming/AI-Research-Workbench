"""模型选择测试：列表 / 切换持久化 / 透传到问答。"""
from __future__ import annotations

from tests.conftest import fake_embed, make_pdf_bytes
from tests.test_metadata_merge import _mk_paper  # noqa: F401


def _mock_ollama(monkeypatch):
    monkeypatch.setattr(
        "app.adapters.model_adapter.list_ollama_models",
        lambda: [{"name": "qwen3:8b", "size": 1}, {"name": "qwen3.5:4b", "size": 1}],
    )


def test_models_list_and_switch_persists(client, monkeypatch):
    _mock_ollama(monkeypatch)
    info = client.get("/api/v1/models").json()
    assert info["ollama_online"] is True
    assert set(info["chat_models"]) == {"qwen3:8b", "qwen3.5:4b"}
    assert info["active_chat_model"] == "qwen3:8b"  # 无设置时回落 providers.yaml 默认

    r = client.put("/api/v1/models/active", json={"kind": "chat", "model": "qwen3.5:4b"})
    assert r.json()["active_chat_model"] == "qwen3.5:4b"
    # 再查一次：持久化生效
    assert client.get("/api/v1/models").json()["active_chat_model"] == "qwen3.5:4b"

    # Ollama 里不存在的模型 → 拒绝
    bad = client.put("/api/v1/models/active", json={"kind": "chat", "model": "no-such"})
    assert bad.status_code == 422
    # embedding 切换暂不开放（需全量重索引）
    emb = client.put("/api/v1/models/active", json={"kind": "embedding", "model": "x"})
    assert emb.status_code == 422


def test_ask_passes_selected_model(client, monkeypatch):
    _mock_ollama(monkeypatch)
    monkeypatch.setattr("app.adapters.model_adapter.embed", fake_embed)
    captured: dict = {}

    def fake_chat(messages, **kw):
        captured["model"] = kw.get("model")
        return " quilting 检索方法见 [1]。"

    monkeypatch.setattr("app.adapters.model_adapter.chat", fake_chat)

    pid = _mk_paper(client, None, "en_sections")
    from tests.test_parsing_retrieval import _run_jobs
    _run_jobs(3)

    client.put("/api/v1/models/active", json={"kind": "chat", "model": "qwen3.5:4b"})
    ar = client.post(f"/api/v1/papers/{pid}/ask", json={"question": "quilting 是什么?"}).json()
    assert captured["model"] == "qwen3.5:4b"
    assert "quilting" in ar["answer"]


def test_ollama_offline_shows_empty_but_api_still_works(client, monkeypatch):
    monkeypatch.setattr("app.adapters.model_adapter.list_ollama_models", lambda: [])
    info = client.get("/api/v1/models").json()
    assert info["ollama_online"] is False and info["chat_models"] == []
    # 默认模型仍可读
    assert info["active_chat_model"] == info["profile_chat_model"]
