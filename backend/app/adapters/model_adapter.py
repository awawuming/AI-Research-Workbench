"""模型适配层（ARCHITECTURE 模块 10）：业务与模型端点之间的唯一通道。

- 协议统一走 OpenAI 兼容；provider 全部来自 backend/config/providers.yaml（配置驱动，
  满足"预留 API 接口：以后接云端 API 或本地 Ollama 都只改配置"）。
- 不知道任何业务实体：只收 messages/texts。
- P2 用到 chat() 与 embed()；structured() 留给 P3。
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml
from openai import OpenAI

CONFIG_PATH = Path(__file__).resolve().parent.parent.parent / "config" / "providers.yaml"


def providers_path():
    from app.core.config import get_settings
    return get_settings().providers_file or CONFIG_PATH


@dataclass
class ProviderProfile:
    name: str
    base_url: str
    api_key: str
    model: str
    kind: str = "chat"  # chat | embedding
    timeout: float = 180.0
    protocol: str = 'chat'
    use_proxy: bool = False
    stream: bool = True


def _expand(value: str) -> str:
    """展开 ${ENV_VAR} 引用。"""
    if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
        return os.environ.get(value[2:-1], "")
    return value


@lru_cache
def load_profiles() -> dict[str, ProviderProfile]:
    raw = yaml.safe_load(providers_path().read_text(encoding="utf-8"))
    profiles: dict[str, ProviderProfile] = {}
    for name, p in (raw.get("providers") or {}).items():
        profiles[name] = ProviderProfile(
            name=name,
            base_url=p["base_url"].rstrip("/"),
            api_key=_expand(p.get("api_key", "ollama")),
            model=p.get("model", ""),
            kind=p.get("kind", "chat"),
            timeout=float(p.get("timeout", 180.0)),
        )
    return profiles


def get_profile(kind: str) -> ProviderProfile:
    """按 kind 取激活 profile（providers.yaml 的 active_chat / active_embedding）。"""
    if kind == 'analysis':
        from app.adapters.analysis_config import profile
        return profile()
    raw = yaml.safe_load(providers_path().read_text(encoding="utf-8"))
    active = raw.get(f"active_{kind}")
    profiles = load_profiles()
    if active not in profiles:
        raise RuntimeError(
            f"providers.yaml 中没有可用的 {kind} profile（active_{kind}={active!r}）"
        )
    return profiles[active]


def _make_client(profile: ProviderProfile, timeout: float) -> OpenAI:
    """构造 OpenAI 客户端。

    trust_env=False：无视系统/环境代理。用户机器开着系统代理（192.168.1.8:8502）时，
    httpx 会把发往 localhost:11434 的模型请求也路由进代理 -> 503/断连（2026-11-08）。
    模型端点全是本地/内网直连，永远不该走代理。
    """
    import httpx

    return OpenAI(
        base_url=profile.base_url,
        api_key=profile.api_key,
        timeout=timeout,
        max_retries=0,
        default_headers={'User-Agent': 'AI-Research-Workbench/0.3'},
        http_client=httpx.Client(trust_env=profile.use_proxy, timeout=timeout),
    )


def chat(messages: list[dict], *, kind: str = "chat", model: str | None = None,
         temperature: float = 0.2, timeout: float | None = None) -> str:
    profile = get_profile(kind)
    with _make_client(profile, timeout or profile.timeout) as client:
        if profile.protocol == 'responses':
            return client.responses.create(model=model or profile.model, input=messages).output_text
        resp = client.chat.completions.create(model=model or profile.model, messages=messages, temperature=temperature)
        return resp.choices[0].message.content or ""


def chat_stream(messages: list[dict], *, kind: str = "chat", model: str | None = None,
                temperature: float = 0.2, timeout: float | None = None):
    """流式对话：逐 token 生成器（SSE 问答用）。"""
    profile = get_profile(kind)
    yield from stream_profile(profile, messages, model=model)


def stream_profile(profile: ProviderProfile, messages: list[dict], *, model=None, session_id: str | None = None):
    headers = {'x-opencode-session': session_id} if profile.name.startswith('opencode') and session_id else None
    with _make_client(profile, profile.timeout) as client:
        if not profile.stream:
            if profile.protocol == 'responses':
                yield client.responses.create(model=model or profile.model, input=messages,
                    max_output_tokens=4096, extra_headers=headers).output_text
            else:
                result = client.chat.completions.create(model=model or profile.model, messages=messages,
                    max_tokens=4096, extra_headers=headers)
                yield result.choices[0].message.content or ''
            return
        if profile.protocol == 'responses':
            stream = client.responses.create(model=model or profile.model, input=messages,
                                             max_output_tokens=4096, stream=True, extra_headers=headers)
            with stream:
                for event in stream:
                    if event.type == 'response.output_text.delta':
                        yield event.delta
                    elif event.type in ('response.failed', 'response.incomplete'):
                        raise RuntimeError('分析生成未完成，请重试')
        else:
            stream = client.chat.completions.create(model=model or profile.model, messages=messages,
                max_tokens=4096, stream=True, extra_headers=headers)
            with stream:
                for chunk in stream:
                    if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
                        yield chunk.choices[0].delta.content


def embed(texts: list[str], *, kind: str = "embedding", model: str | None = None) -> list[list[float]]:
    """批量 embedding。

    - 按"条数 ≤ MAX_BATCH 且总字符 ≤ MAX_CHARS"分批：Ollama 的 bge-m3 上下文槽
      只有 8192 tokens，一批塞太多（约 >8K tokens）会直接 503（2026-11-08 索引失败根因）。
    - 请求失败（503/加载中/瞬时连接问题）→ 对半拆分重试，直到单条仍失败才抛出。
    """
    profile = get_profile(kind)
    with _make_client(profile, 300.0) as client:
        return _embed_batches(client, texts, model or profile.model)


def _embed_batches(client, texts, model):
    out: list = [None] * len(texts)
    MAX_BATCH, MAX_CHARS = 8, 6000

    def do(ids: list[int]) -> None:
        if not ids:
            return
        try:
            resp = client.embeddings.create(
                model=model, input=[texts[i] for i in ids])
        except Exception as exc:  # noqa: BLE001
            if len(ids) == 1:
                raise
            msg = str(exc).lower()
            transient = ("503" in msg or "loading" in msg or "connection" in msg
                         or "timed out" in msg or "too large" in msg or "400" in msg)
            if not transient:
                raise
            import time as _time

            _time.sleep(2)
            mid = len(ids) // 2
            do(ids[:mid])
            do(ids[mid:])
            return
        if sorted(d.index for d in resp.data) != list(range(len(ids))):
            raise RuntimeError("embedding 返回的索引或条数不完整")
        for i, d in zip(ids, sorted(resp.data, key=lambda value: value.index)):
            out[i] = d.embedding

    ids: list[int] = []
    budget = 0
    for i, t in enumerate(texts):
        if ids and (budget + len(t) > MAX_CHARS or len(ids) >= MAX_BATCH):
            do(ids)
            ids, budget = [], 0
        ids.append(i)
        budget += len(t)
    do(ids)
    return out


def ollama_base_url() -> str | None:
    """providers.yaml 里约定键名 ollama-* 的 profile 即本地 Ollama（base_url 去掉 /v1）。"""
    for name, p in load_profiles().items():
        if name.startswith("ollama"):
            return p.base_url.removesuffix("/v1")
    return None


def list_ollama_models() -> list[dict]:
    """列出本地 Ollama 已安装模型（/api/tags）。Ollama 离线返回空列表。"""
    import httpx

    base = ollama_base_url()
    if base is None:
        return []
    try:
        resp = httpx.get(f"{base}/api/tags", timeout=5.0, trust_env=False)
        resp.raise_for_status()
    except Exception:  # noqa: BLE001 - 离线时下拉框为空即可
        return []
    return [
        {"name": m.get("name", ""), "size": m.get("size")}
        for m in resp.json().get("models", [])
        if m.get("name")
    ]
