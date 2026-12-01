"""Backend-only analysis configuration. Secrets never enter API responses or exports."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock
from time import time_ns
from urllib.parse import urlsplit

from app.core.config import get_settings

_LOCK = RLock()
PRESETS = {
    'deepseek': {'base_url': 'https://api.deepseek.com', 'model': 'deepseek-flash', 'key_env': 'DEEPSEEK_API_KEY'},
    'opencode': {'base_url': 'https://opencode.ai/inference/openai/v1', 'model': '', 'key_env': 'OPENCODE_API_KEY'},
    'opencode-go': {'base_url': 'https://opencode.ai/inference/go/openai/v1', 'model': '', 'key_env': 'OPENCODE_API_KEY'},
    'custom': {'base_url': '', 'model': '', 'key_env': 'ARW_ANALYSIS_API_KEY'},
}
DEFAULT = {'enabled': False, 'provider': 'deepseek', 'base_url': PRESETS['deepseek']['base_url'],
           'model': PRESETS['deepseek']['model'], 'protocol': 'chat', 'timeout': 90,
           'stream': True, 'use_proxy': False, 'revision': 0}


def config_path() -> Path:
    return get_settings().data_dir / 'private' / 'analysis.json'


def read() -> dict:
    with _LOCK:
        path = config_path()
        if not path.exists():
            return dict(DEFAULT)
        try:
            return {**DEFAULT, **json.loads(path.read_text(encoding='utf-8'))}
        except (ValueError, OSError):
            raise RuntimeError('分析模型配置不可读，请在模型设置中重新保存') from None


def key_for(config: dict) -> str:
    return config.get('_api_key') or os.environ.get(PRESETS[config['provider']]['key_env'], '')


def public(config: dict | None = None) -> dict:
    config = config or read()
    return {**{k: v for k, v in config.items() if not k.startswith('_')},
            'has_api_key': bool(key_for(config)),
            'presets': PRESETS,
            'usage_note': 'OpenCode Go 主要面向编码代理；论文分析请核对套餐适用性，或使用 Console 按量接口。'}


def save(body: dict) -> dict:
    with _LOCK:
        current = read()
        url = body['base_url'].rstrip('/')
        parsed = urlsplit(url)
        if (parsed.scheme not in ('https', 'http') or not parsed.hostname or parsed.username
                or parsed.password or parsed.query or parsed.fragment
                or (parsed.scheme == 'http' and parsed.hostname not in ('localhost', '127.0.0.1', '::1'))):
            raise ValueError('API 地址须为 HTTPS；仅本机接口允许 HTTP，且地址不能包含凭据或查询参数')
        if parsed.path.endswith(('/chat/completions', '/responses')):
            raise ValueError('请填写 API 根地址，不要包含 chat/completions 或 responses 路径')
        same = current['provider'] == body['provider'] and current['base_url'] == url
        key = current.get('_api_key', '') if same else ''
        if body.get('clear_key'):
            key = ''
        elif body.get('api_key'):
            key = body['api_key'].get_secret_value().strip()
        config = {k: body[k] for k in DEFAULT if k not in ('revision', 'base_url')}
        config.update(base_url=url, revision=time_ns(), _api_key=key)
        if config['enabled'] and (not config['model'].strip() or not key_for(config)):
            raise ValueError('启用远程分析前请填写模型名称和 API Key（或在后端设置对应环境变量）')
        path = config_path(); path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as file:
            temp = Path(file.name)
            os.chmod(temp, 0o600)
            json.dump(config, file, ensure_ascii=False)
        os.replace(temp, path)
        return public(config)


def profile(config=None):
    from app.adapters.model_adapter import ProviderProfile
    config = config or read()
    if not config['enabled']:
        raise RuntimeError('请先在模型设置中启用分析 API；本地阅读与 embedding 检索仍可使用')
    key = key_for(config)
    if not key:
        raise RuntimeError('分析 API Key 未配置')
    return ProviderProfile(name=config['provider'], base_url=config['base_url'], model=config['model'],
                           api_key=key, timeout=config['timeout'], protocol=config['protocol'],
                           use_proxy=config['use_proxy'], stream=config['stream'])
